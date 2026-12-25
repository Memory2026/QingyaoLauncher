# -*- coding: utf-8 -*-
"""UI19.28 r7.6：版本/实例列表聚合、图标入口、删除/设置动作。

云主机无显示服务器时只做源码断言和 object.__new__ mock 测试，不创建 Tk 根窗口。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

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


gui_src = read("launcher/gui.py")

# ---------- 静态结构：聚合、图标、删除/设置、右键菜单 ----------
for token in [
    "def _build_version_select_display_rows",
    "def _version_select_group_key",
    "def _version_select_row_image",
    "def _selected_version_select_row",
    "def _show_version_select_context_menu",
    "def _delete_selected_version_select_item",
    "def _delete_version_select_item",
    "选中条目设置",
    "删除所选",
    "def _version_select_row_id",
    "icon_label = tk.Label(icon_holder, bg=bg, image=photo",
]:
    check(token in gui_src, f"gui.py 包含 {token}")

check(
    "版本设置 / 详情" not in gui_src.split("def _build_version_select_panel")[1].split("def refresh_version_sources")[0],
    "版本选择页底部操作区不恢复旧的“版本设置 / 详情”按钮",
)
check(
    "shutil.move(path, dest)" in gui_src and "localfiles.delete_path(path, os.path.dirname(path) or path)" in gui_src,
    "版本删除可选备份移动；目录删除走 localfiles.delete_path 允许目录校验",
)
check(
    "self.version_select_items = entries" in gui_src,
    "底层扫描条目仍保留在 version_select_items，聚合不删数据",
)

from launcher import gui as gui_mod  # noqa: E402

# 无头环境下所有提示框都不能阻塞；确认框由各用例单独替换。
gui_mod.messagebox.showinfo = lambda *args, **kwargs: None
gui_mod.messagebox.showerror = lambda *args, **kwargs: None
gui_mod.messagebox.showwarning = lambda *args, **kwargs: None


class FakeTree:
    def __init__(self, selection: tuple[str, ...] = ()) -> None:
        self._selection = selection

    def selection(self) -> tuple[str, ...]:
        return self._selection


def make_app() -> gui_mod.LauncherApp:
    app = object.__new__(gui_mod.LauncherApp)
    app.cfg = {"instances": [], "active_instance_id": "default"}
    app.versions = []
    app.version_select_items = []
    app.version_select_display_rows = []
    app.refresh_version_select_list = lambda: None
    app.refresh_installed = lambda: None
    app.refresh_instances = lambda: None
    app.refresh_version_sources = lambda select_path=None: None
    app._render_version_cards = lambda versions: None
    return app


# ---------- 聚合：Fabric 同组合合并，原版独立，中文整合包名保留 ----------
app = make_app()
entries = [
    {
        "kind": "version",
        "name": "fabric-loader-0.20.1-26.4.1",
        "title": "fabric-loader-0.20.1-26.4.1",
        "subtitle": "26.4.1 · Fabric · 0.20.1 · 本地已安装",
        "path": "/game/versions/fabric-loader-0.20.1-26.4.1",
        "loader": "fabric",
        "game_version": "26.4.1",
        "loader_version": "0.20.1",
    },
    {
        "kind": "version",
        "name": "26.4.1",
        "title": "26.4.1",
        "subtitle": "26.4.1 · 本地已安装",
        "path": "/game/versions/26.4.1",
        "loader": "vanilla",
        "game_version": "26.4.1",
        "loader_version": "",
    },
    {
        "kind": "version",
        "name": "fabric-loader-0.20.1-26.4.1-extra",
        "title": "fabric-loader-0.20.1-26.4.1-extra",
        "subtitle": "26.4.1 · Fabric · 0.20.1 · 本地已安装",
        "path": "/game/versions/fabric-loader-0.20.1-26.4.1-extra",
        "loader": "fabric",
        "game_version": "26.4.1",
        "loader_version": "0.20.1",
    },
    {
        "kind": "modpack",
        "name": "cn-modpack-folder",
        "title": "原始中文整合包名",
        "subtitle": "整合包 · Fabric · 本地实例",
        "path": "/game/instances/cn-modpack-folder",
        "instance_id": "inst-cn",
        "loader": "fabric",
        "game_version": "26.4.1",
        "loader_version": "0.20.1",
    },
]
rows = app._build_version_select_display_rows(entries)
check(len(rows) == 3, f"4 个底层条目聚合为 3 个显示行（实际 {len(rows)}）")
fabric_row = rows[0]
vanilla_row = rows[1]
modpack_row = rows[2]
check(fabric_row["kind"] == "version" and len(fabric_row["items"]) == 2, "同游戏版本+Fabric 0.20.1 合并为一行")
check(fabric_row["title"] == "26.4.1 · Fabric 0.20.1", f"Fabric 显示名使用版本+加载器，不使用内部编号：{fabric_row['title']}")
check("fabric-loader" not in fabric_row["title"], "聚合行标题不直接显示 fabric-loader 内部编号")
check(vanilla_row["title"] == "26.4.1" and vanilla_row["primary"]["loader"] == "vanilla", "原版 26.4.1 保持独立条目")
check(modpack_row["title"] == "原始中文整合包名", "整合包保留导入时原始中文名称")
check(modpack_row["primary"]["instance_id"] == "inst-cn", "中文整合包底层 instance_id 仍保留")

# ---------- 行选择映射到 primary 底层条目 ----------
app.version_select_display_rows = rows
app.version_select_tree = FakeTree(("row-0",))
selected = app._selected_version_select_item()
check(selected is not None and selected["name"] == "fabric-loader-0.20.1-26.4.1", "选中聚合行时返回代表底层 Fabric 版本条目")
app.version_select_tree = FakeTree(("row-2",))
selected_modpack = app._selected_version_select_item()
check(selected_modpack is not None and selected_modpack["title"] == "原始中文整合包名", "选中中文整合包行返回原条目")

# ---------- 删除版本：r7.7 确认框三选一（永久删除 / 移到 backup） ----------
with tempfile.TemporaryDirectory() as tmp:
    game_dir = os.path.join(tmp, "game")
    version_dir = os.path.join(game_dir, "versions", "fabric-loader-0.20.1-26.4.1")
    os.makedirs(version_dir)
    with open(os.path.join(version_dir, "fabric-loader-0.20.1-26.4.1.json"), "w", encoding="utf-8") as f:
        f.write("{}")
    app2 = make_app()
    app2.version_select_tree = FakeTree(("row-0",))
    item = {
        "kind": "version",
        "name": "fabric-loader-0.20.1-26.4.1",
        "title": "26.4.1 · Fabric 0.20.1",
        "path": version_dir,
        "source_path": game_dir,
    }
    original_askyesnocancel = gui_mod.messagebox.askyesnocancel
    gui_mod.messagebox.askyesnocancel = lambda *args, **kwargs: False  # 否 = 移到 backup
    try:
        ok = app2._delete_version_select_item(item)
    finally:
        gui_mod.messagebox.askyesnocancel = original_askyesnocancel
    check(ok is True, "版本删除方法返回成功")
    check(not os.path.exists(version_dir), "版本目录已从原位置移走")
    backup_root = os.path.join(game_dir, "backup")
    check(os.path.isdir(backup_root) and any(os.scandir(backup_root)), "选择「否」时版本目录进入 backup 备份目录")

with tempfile.TemporaryDirectory() as tmp:
    game_dir = os.path.join(tmp, "game")
    version_dir = os.path.join(game_dir, "versions", "26.4.1")
    os.makedirs(version_dir)
    app2b = make_app()
    hard_item = {"kind": "version", "name": "26.4.1", "title": "26.4.1",
                 "path": version_dir, "source_path": game_dir}
    gui_mod.messagebox.askyesnocancel = lambda *args, **kwargs: True  # 是 = 永久删除
    try:
        ok = app2b._delete_version_select_item(hard_item)
    finally:
        gui_mod.messagebox.askyesnocancel = original_askyesnocancel
    check(ok is True and not os.path.exists(version_dir), "选择「是」时版本目录被永久删除（r7.7 要求删除目录）")

    app2c = make_app()
    version_dir2 = os.path.join(game_dir, "versions", "26.4.2")
    os.makedirs(version_dir2)
    cancel_item = {"kind": "version", "name": "26.4.2", "title": "26.4.2",
                   "path": version_dir2, "source_path": game_dir}
    gui_mod.messagebox.askyesnocancel = lambda *args, **kwargs: None  # 取消
    try:
        ok = app2c._delete_version_select_item(cancel_item)
    finally:
        gui_mod.messagebox.askyesnocancel = original_askyesnocancel
    check(ok is False and os.path.isdir(version_dir2), "选择「取消」时不做任何改动")

original_askyesno = gui_mod.messagebox.askyesno

# ---------- 删除实例记录：不删外部文件夹 ----------
app3 = make_app()
app3.cfg = {
    "instances": [
        {"id": "inst1", "name": "测试实例", "game_directory": "/tmp/ext-game"},
        {"id": "inst2", "name": "保留实例", "game_directory": "/tmp/keep-game"},
    ],
    "active_instance_id": "inst1",
}
inst_item = {"kind": "instance", "name": "inst1", "title": "测试实例", "path": "/tmp/ext-game", "instance_id": "inst1"}
gui_mod.messagebox.askyesno = lambda *args, **kwargs: True
try:
    ok = app3._delete_version_select_item(inst_item)
finally:
    gui_mod.messagebox.askyesno = original_askyesno
check(ok is True, "实例记录删除方法返回成功")
check(all(i.get("id") != "inst1" for i in app3.cfg["instances"]), "实例记录已从配置移除")

# ---------- 外部存档/文件夹删除：走 allowed_root 校验 ----------
with tempfile.TemporaryDirectory() as tmp:
    game_dir = os.path.join(tmp, "game")
    save_dir = os.path.join(game_dir, "saves", "世界")
    os.makedirs(save_dir)
    app4 = make_app()
    save_item = {"kind": "save", "name": "世界", "title": "世界", "path": save_dir, "source_path": game_dir}
    gui_mod.messagebox.askyesno = lambda *args, **kwargs: True
    try:
        ok = app4._delete_version_select_item(save_item)
    finally:
        gui_mod.messagebox.askyesno = original_askyesno
    check(ok is True and not os.path.exists(save_dir), "存档文件夹在允许的游戏目录内被删除")

# ---------- 聚合行整组删除：确认一次后遍历组内全部条目，避免只删 primary ----------
app5 = make_app()
group_items = [
    {"kind": "version", "name": "fabric-loader-a", "path": "/game/versions/a"},
    {"kind": "version", "name": "fabric-loader-b", "path": "/game/versions/b"},
]
app5.version_select_display_rows = [
    {"kind": "version", "type_label": "Fabric", "title": "26.4.1 · Fabric",
     "items": group_items, "primary": group_items[0]},
    {"kind": "version", "type_label": "原版", "title": "26.4.1",
     "items": [{"kind": "version", "name": "26.4.1", "path": "/game/versions/v"}],
     "primary": {"kind": "version", "name": "26.4.1", "path": "/game/versions/v"}},
]
delete_calls = []


def fake_delete_group_item(item, close_window=None, confirm=True, mode=None):
    delete_calls.append((item["name"], confirm, mode))
    return True


app5._delete_version_select_item = fake_delete_group_item
app5._select_version_select_row = lambda idx, see=True: app5.version_select_display_rows[idx]
app5._update_version_select_status = lambda: None
app5._apply_version_select_row_style = lambda idx, active: None
app5._after_version_select_delete = lambda **kwargs: None
original_askyesnocancel = gui_mod.messagebox.askyesnocancel
gui_mod.messagebox.askyesnocancel = lambda *args, **kwargs: True
try:
    app5._delete_version_select_row(0)
finally:
    gui_mod.messagebox.askyesnocancel = original_askyesnocancel
check(len(delete_calls) == 2, "聚合行删除会遍历组内全部版本条目")
check(all(confirm is False for _n, confirm, _m in delete_calls), "组确认后逐项删除不再重复弹确认框")
check(len({mode for _n, _c, mode in delete_calls}) == 1, "整组共用同一种删除模式（一次确认决定全部条目）")

# 最后一条不可删除：给出明确提示而不是静默失败
app5.version_select_display_rows = app5.version_select_display_rows[:1]
warned = []
original_showwarning = gui_mod.messagebox.showwarning
gui_mod.messagebox.showwarning = lambda *args, **kwargs: warned.append(args)
try:
    ok_last = app5._delete_version_select_row(0)
finally:
    gui_mod.messagebox.showwarning = original_showwarning
check(ok_last is False and warned, "删除最后一条实例时弹出明确提示并中止（至少保留一个可用实例）")

# ---------- 扫描文件夹复用/新建实例后必须激活 ----------
app6 = make_app()
app6.cfg = {"instances": []}
original_create_instance = gui_mod.inst_mod.create_instance
original_set_active = gui_mod.inst_mod.set_active
created_inst = {"id": "inst-new", "name": "新实例", "game_directory": "/tmp/game"}
set_active_calls = []
gui_mod.inst_mod.create_instance = lambda cfg, name, game_directory=None: created_inst
gui_mod.inst_mod.set_active = lambda cfg, instance_id: set_active_calls.append(instance_id)
try:
    ensured = app6._ensure_instance_for_folder("/tmp/game", "新实例")
finally:
    gui_mod.inst_mod.create_instance = original_create_instance
    gui_mod.inst_mod.set_active = original_set_active
check(ensured is created_inst and set_active_calls == ["inst-new"], "新建实例后立即 set_active，避免仍停留在旧实例")

print(f"\nUI19.28 r7.6 版本列表聚合/动作测试：PASS={PASS} FAIL={FAIL}")
if __name__ == "__main__":
    raise SystemExit(0 if FAIL == 0 else 1)
