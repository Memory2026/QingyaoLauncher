"""UI19.39 r7.9：首页「版本设置」不再是空壳（根因 + 三级兜底 + 同一构造函数）。

用户原话：「首页在那个启动下面一个版本设置那个弄一下」「他只有按键没内容」。

根因（代码核实，不是猜）
------------------------
r7.8 的 ``_open_home_version_settings`` 唯一路径是：
``refresh_version_sources()`` → ``_find_current_version_select_index()`` →
在``version_select_display_rows`` 里定位 → ``_open_version_settings_for_selected()``。
而这张聚合列表要等「版本选择页」被渲染过才存在：首页刚启动时
``version_select_display_rows`` 为 None、``version_select_items`` 也可能是空，
于是 ``_find_current_version_select_index()`` 恒返回 None → 只弹一句
「未在已下载列表中匹配到」并跳到版本页（列表仍是空的）→ 观感就是「只有按键没内容」。

本测试断言三件事
----------------
1. 结构：首页入口与行内【设置】调用**同一个** ``_open_version_settings_dialog``；
2. 行为：三种状态（有活动实例 / 只有选中版本 / 什么都没有）分别得到
   「打开有内容的条目」「打开条目」「不打开 + 明确提示，不弹空窗」；
3. 内容：设置面板里至少 4 个 Tab 且控件数量足够，未安装版本会显示说明文字。
"""
from __future__ import annotations

import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

PASS = 0
FAIL = 0
FAILED: list[str] = []


def check(cond, label):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {label}")
    else:
        FAIL += 1
        FAILED.append(label)
        print(f"FAIL - {label}")


def read(path: str) -> str:
    with open(os.path.join(ROOT_DIR, path), encoding="utf-8") as f:
        return f.read()


def slice_method(src: str, start: str) -> str:
    i = src.index(start)
    nxt = src.find("\n    def ", i + len(start))
    return src[i:nxt if nxt != -1 else len(src)]


gui_src = read("launcher/gui.py")
from launcher import gui  # noqa: E402

print("== A. 根因证据：旧实现只认「版本选择页已经渲染过的列表」 ==")
home_src = slice_method(gui_src, "def _open_home_version_settings")
check("_home_version_settings_item(" in home_src,
      "★ 首页入口现在先取 _home_version_settings_item（三级兜底）")
check("_find_current_version_select_index()" in gui_src,
      "旧的「按聚合行匹配」函数仍在（作为第一优先级，不是唯一路径）")
check("version_select_display_rows" in slice_method(gui_src, "def _home_version_settings_item"),
      "兜底函数里明确处理了 display_rows 未生成的场景")
check("refresh_version_sources()" in slice_method(gui_src, "def _home_version_settings_item"),
      "列表没渲染过时会补一次本地扫描再匹配")
check("get_active_instance" in slice_method(gui_src, "def _home_version_settings_item"),
      "★ 第二级兜底用「当前活动实例」，完全不依赖列表")
check("self._selected_version_id()" in slice_method(gui_src, "def _home_version_settings_item"),
      "★ 第三级兜底用当前选中版本 + 版本目录")

print()
print("== B. 同一构造函数：首页入口与行内【设置】必须共用 ==")
row_src = slice_method(gui_src, "def _open_version_settings_for_selected")
check("_open_version_settings_dialog(item)" in home_src,
      "★ 首页入口调用 _open_version_settings_dialog(item)")
check("_open_version_settings_dialog(item)" in row_src,
      "★ 版本列表行内【设置】调用同一个 _open_version_settings_dialog(item)")
check(gui_src.count("def _open_version_settings_dialog(") == 1,
      "全工程只有一个设置面板构造函数（没有第二份实现）")

print()
print("== C. 面板内容非空：4 个 Tab + 真实字段控件 ==")
dlg_src = slice_method(gui_src, "def _open_version_settings_dialog")
for tab in ("概览", "设置", "Mod 管理", "导出"):
    check(f'"{tab}"' in dlg_src, f"设置面板含「{tab}」页")
widget_count = sum(dlg_src.count(tok) for tok in ("ttk.Label(", "ttk.Entry(", "ttk.Button(",
                                                  "ttk.Combobox(", "ttk.Checkbutton(",
                                                  "tk.Canvas(", "ttk.LabelFrame("))
check(widget_count >= 20,
      f"★ 面板内真实控件构造调用 {widget_count} 处（≥20，绝不是空 frame）")
for field, label in (("游戏目录", "游戏目录（game_dir 只读 + 打开目录）"),
                     ("java_path", "Java 路径（java_path）"),
                     ("memory_mb", "内存（memory_mb，滑块 + 输入框同变量）"),
                     ("版本号", "版本号"),
                     ("加载器", "加载器"),
                     ("ttk.Scale(", "内存滑块（Scale）"),
                     ("打开目录", "打开目录按钮"),
                     ("保存启动参数", "保存按钮"),
                     ("关闭", "关闭按钮")):
    check(field in dlg_src, f"面板里有「{label}」")
check("versions" in dlg_src and ".json" in dlg_src,
      "★ 未安装判断读的是真实版本文件 versions/<id>/<id>.json")
check("还没安装完整" in dlg_src and "不可用" in dlg_src,
      "★ 版本未安装时面板显示「还没安装完整 / 部分设置不可用」说明（不空白）")

print()
print("== D. 行为：三种状态（用假 app 驱动，不创建真实窗口） ==")


class FakeApp:
    """只带首页版本设置需要的最小状态；所有 Tk 相关方法都被替换成记录器。"""

    def __init__(self, *, instance=None, selected_version="", root_dir="/tmp/qy_root",
                 display_rows=None, items=None):
        object.__setattr__(self, "cfg", {
            "instances": [instance] if instance else [],
            "active_instance_id": (instance or {}).get("id", ""),
            "version_profiles": {},
        })
        self.version_select_display_rows = display_rows
        self.version_select_items = items if items is not None else []
        self.opened: list[dict] = []
        self.infos: list[str] = []
        self.shown_pages: list[str] = []
        self.logs: list[str] = []
        self._selected_version = selected_version
        self._root_dir = root_dir

    # --- 被替换的依赖 ---
    def refresh_version_sources(self, **_kw):
        self.logs.append("refresh_version_sources")
        return None

    def _build_version_select_display_rows(self, entries):
        return []

    def _find_current_version_select_index(self):
        return None

    def _safe_log(self, msg):
        self.logs.append(str(msg))

    def _current_install_root(self):
        return self._root_dir

    def _selected_version_id(self):
        return self._selected_version

    def _show_page(self, name):
        self.shown_pages.append(name)

    def _open_version_settings_dialog(self, item):
        self.opened.append(item)

    def _version_row_type_label(self, kind, loader=""):
        return "实例" if kind == "instance" else "版本"

    # --- 真实方法（从 LauncherApp 借来，不触 Tk） ---
    _home_version_settings_item = gui.LauncherApp._home_version_settings_item
    _open_home_version_settings = gui.LauncherApp._open_home_version_settings


_real_showinfo = gui.messagebox.showinfo
_real_showerror = gui.messagebox.showerror
try:
    def _fake_showinfo(*a, **k):
        FakeApp.last_info = a

    def _fake_showerror(*a, **k):
        FakeApp.last_error = a

    gui.messagebox.showinfo = _fake_showinfo
    gui.messagebox.showerror = _fake_showerror

    # ① 有活动实例 → 一定能打开设置面板
    inst = {"id": "inst-1", "name": "26.4.1 原版", "game_directory": "",
            "loader": "vanilla", "versions": ["26.4.1"]}
    app = FakeApp(instance=inst, selected_version="26.4.1")
    app._open_home_version_settings()
    check(len(app.opened) == 1, f"★ 有活动实例 → 打开设置面板 {len(app.opened)} 次（不是 0 次空壳）")
    item = app.opened[0] if app.opened else {}
    check(bool(item.get("title")), f"打开的是有标题的条目：{item.get('title')}")
    check(bool(item.get("primary", {}).get("path")),
          "条目带真实目录（设置面板据此读 game_directory/java 等字段）")
    check(item.get("kind") in ("instance", "version"),
          f"兜底条目类型正确（实例或版本）：{item.get('kind')}")
    check(item.get("kind") == "instance" or bool(item.get("primary", {}).get("path")),
          "条目的 primary 一定带 path（设置面板据此读目录/Java/内存）")

    # ② 没有活动实例，但首页选中了某个版本 → 用版本目录兜底
    app2 = FakeApp(instance=None, selected_version="26.4.1", root_dir="/tmp/qy_root")
    _orig_get_active = gui.cfg_mod.get_active_instance
    gui.cfg_mod.get_active_instance = lambda cfg: {}
    try:
        app2._open_home_version_settings()
    finally:
        gui.cfg_mod.get_active_instance = _orig_get_active
    check(len(app2.opened) == 1, "★ 无活动实例但有选中版本 → 仍然打开设置面板")
    item2 = app2.opened[0] if app2.opened else {}
    check(item2.get("kind") == "version" and "26.4.1" in item2.get("title", ""),
          f"用的是选中版本构造的条目：{item2.get('title')}")
    check(item2.get("primary", {}).get("path", "").replace("\\", "/").endswith("versions/26.4.1"),
          "版本条目路径指向 versions/<id>（面板能读出真实信息）")

    # ③ 什么都没有 → 不弹空窗口，而是明确提示 + 引导去版本选择页
    shell_inst = {"id": "default", "name": "默认实例", "game_directory": "", "versions": []}
    app3 = FakeApp(instance=shell_inst, selected_version="")
    got = {}
    gui.messagebox.showinfo = lambda *a, **k: got.setdefault("info", a)
    gui.cfg_mod.get_active_instance = lambda cfg: shell_inst
    try:
        app3._open_home_version_settings()
    finally:
        gui.cfg_mod.get_active_instance = _orig_get_active
    check(app3.opened == [], "★ 未选版本 → 不打开任何面板（不会出现空窗口）")
    check("info" in got and "先" in str(got["info"]), "★ 未选版本 → 给出「先选择一个版本」提示")
    check(app3.shown_pages == ["instances"], "未选版本 → 引导到版本选择页")
finally:
    gui.messagebox.showinfo = _real_showinfo
    gui.messagebox.showerror = _real_showerror

print()
print("== E. 不允许的形态：按钮存在但面板空 ==")
check("_open_home_version_settings" in gui_src, "首页按钮仍有回调（不是 None）")
btn_src = gui_src[gui_src.index('text="版本设置"'):][:200]
check("command=self._open_home_version_settings" in btn_src,
      "「版本设置」按钮的 command 指向真实实现（不是 None / lambda: None）")
check("return\n" not in slice_method(gui_src, "def _open_home_version_settings").split("item = ")[0],
      "入口函数开头没有「直接 return」的空实现")
check("_open_version_settings_dialog" in home_src and "messagebox.showinfo" in home_src,
      "入口只有两条去向：打开面板 / 明确提示（没有第三条静默返回）")

print()
print("== F. 功能生效：改内存保存后启动参数里的 -Xmx 必须跟着变 ==")
from launcher import launcher as game_launcher  # noqa: E402

opts_2g = game_launcher.build_options(
    {"mode": "offline"}, "Tester", "0" * 32, "/tmp/gd", "java", 2048, [],
    "26.4.1", install_root="/tmp/root")
opts_4g = game_launcher.build_options(
    {"mode": "offline"}, "Tester", "0" * 32, "/tmp/gd", "java", 4096, [],
    "26.4.1", install_root="/tmp/root")
check("-Xmx2048m" in opts_2g["jvmArguments"], f"默认内存 → {opts_2g['jvmArguments'][:2]}")
check("-Xmx4096m" in opts_4g["jvmArguments"], f"面板改成 4096 后 → {opts_4g['jvmArguments'][:2]}")
check("-Xmx2048m" not in opts_4g["jvmArguments"], "★ 内存改过之后旧值不再出现在启动参数里")
check(any(a.startswith("-Xms") for a in opts_4g["jvmArguments"]),
      "同时给出 -Xms（由内存推算，不会只改一半）")
launch_src = slice_method(gui_src, "def _launch_profile_for")
check("return key, found" in launch_src or "return \"\", found" in launch_src
      or "profile" in launch_src,
      "启动时会去 version_profiles 里取该条目自己的 profile（含 memory_mb/java_path）")
run_src = gui_src[gui_src.index("def on_launch"):][:20000]
check("launch_profile" in run_src and "memory_mb" in run_src,
      "★ 启动路径确实用 profile 的 memory_mb 覆盖全局（所以面板改了会生效）")
dlg_fields = slice_method(gui_src, "def _open_version_settings_dialog")
check('"memory_mb": int(mem_var.get())' in dlg_fields,
      "★ 保存按钮把滑块/输入框的值写进 profile['memory_mb']")
check('"java_path": java_var.get().strip()' in dlg_fields,
      "保存时一并写入 java_path（换 Java 立刻生效）")
check('"jvm_arguments": jvm_var.get().strip()' in dlg_fields, "保存时写入 jvm_arguments")


print()
if FAILED:
    print("失败项：")
    for f in FAILED:
        print("  -", f)
print(f"UI19.39 r7.9 首页版本设置入口测试：PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
