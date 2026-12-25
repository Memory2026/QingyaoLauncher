# -*- coding: utf-8 -*-
"""UI19.30 r7.7：实例列表卡片行（图标+版本+加载器+名称+行内设置/删除）。

覆盖：
1. 实际启用 UI 构建链（_build_instances_page → _build_version_select_panel → _render_version_select_rows）；
2. 卡片行控件结构与点击选中、行内「设置」「删除」按钮；
3. 点击选中映射内部版本 ID（不使用 fabric-loader 编号当显示名）；
4. 「设置」只打开当前条目的独立配置（同目录多版本互不共享 key）；
5. 删除确认弹窗文案、确认后删除目录、取消不改动、删除后刷新与选中态、至少保留一个；
6. 中文整合包名称（UTF-8 / GBK 两种编码）不乱码；
7. 左侧入口（路径显示 / 添加已有文件夹 / 导入整合包）仍在；
8. 构建标识 build_stamp() 与窗口标题、底栏位置；
9. r7.6 已完成能力不回退。

云主机无显示服务器：只用源码静态断言 + object.__new__ + 假控件，不创建真实 Tk 根窗口。
"""
from __future__ import annotations

import json
import os
import re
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


def slice_src(src: str, start_marker: str, end_marker: str) -> str:
    start = src.index(start_marker)
    end = src.index(end_marker, start)
    return src[start:end]


gui_src = read("launcher/gui.py")

# ---------------- 1. 实际启用的 UI 构建链 ----------------
check(
    'self._safe_build_page("instances", self._build_instances_page' in gui_src,
    "instances 页由主窗口 _safe_build_page 真实构建（不是死代码分支）",
)
check(
    "self._build_version_select_panel(parent)" in slice_src(
        gui_src, "def _build_instances_page", "def _build_accounts_page"
        if "def _build_accounts_page" in gui_src else "def _build_settings_page"),
    "_build_instances_page 内调用 _build_version_select_panel",
)
panel_src = slice_src(gui_src, "def _build_version_select_panel", "def refresh_version_sources")
check("_render_version_select_rows(rows)" in slice_src(gui_src, "def refresh_version_select_list", "def _on_version_select_inner_configure"),
      "refresh_version_select_list 真实调用 _render_version_select_rows（渲染已接线）")
check("self.version_select_tree = None" in panel_src and "version_select_tree.insert" not in gui_src,
      "旧 Treeview 行插入代码已整体替换为卡片行，无残留第二套列表渲染")
check("tk.Canvas(" in panel_src and "self.version_select_inner" in panel_src,
      "列表容器为 Canvas + inner Frame（可容纳行内按钮）")
# 只有一套版本选择页实现
check(gui_src.count("def _build_version_select_panel") == 1, "版本选择页构建函数唯一，不存在并存的旧布局分支")
check(gui_src.count("def refresh_version_select_list") == 1, "版本列表刷新函数唯一")

# ---------------- 2. 卡片行控件结构与按钮 ----------------
for token in [
    "def _build_version_select_row",
    'text="设置"',
    'text="删除"',
    'text="＋ 添加已有文件夹"',
    'text="⬇ 导入整合包 / 实例"',
    "self.version_source_path_var",
    "cursor=\"hand2\"",
    'widget.bind("<Button-1>"',
    'widget.bind("<Double-Button-1>"',
]:
    check(token in gui_src, f"gui.py 包含 {token}")

from launcher import gui as gui_mod  # noqa: E402

gui_mod.messagebox.showinfo = lambda *args, **kwargs: None
gui_mod.messagebox.showerror = lambda *args, **kwargs: None
gui_mod.messagebox.showwarning = lambda *args, **kwargs: None


class FakeWidget:
    """记录 Tk 调用的假控件，用于无头环境验证行结构与绑定。"""

    instances: list["FakeWidget"] = []

    def __init__(self, master=None, **kwargs):
        self.master = master
        self.kwargs = dict(kwargs)
        self.bindings: dict[str, list] = {}
        self.packed: list[tuple] = []
        self.gridded: list[tuple] = []
        FakeWidget.instances.append(self)

    def pack(self, *args, **kwargs):
        self.packed.append((args, kwargs))
        return self

    def grid(self, *args, **kwargs):
        self.gridded.append((args, kwargs))
        return self

    def columnconfigure(self, *args, **kwargs):
        return None

    def grid_propagate(self, *args, **kwargs):
        return None

    def configure(self, **kwargs):
        self.kwargs.update(kwargs)

    config = configure

    def bind(self, sequence, func=None, add=None):
        self.bindings.setdefault(sequence, []).append(func)

    def winfo_children(self):
        return []

    def destroy(self):
        return None


def make_app(cfg: dict | None = None) -> gui_mod.LauncherApp:
    app = object.__new__(gui_mod.LauncherApp)
    app.cfg = cfg if cfg is not None else {"instances": [], "active_instance_id": "default"}
    app.versions = []
    app.version_select_items = []
    app.version_select_display_rows = []
    app.version_select_selected_index = None
    app.version_select_source_path = "/tmp/game"
    app._current_game_dir = lambda: "/tmp/game"
    app._selected_version_id = lambda: str(getattr(app, "version_var_value", ""))
    app._selected_instance_id = lambda: str(app.cfg.get("active_instance_id") or "default")
    app.version_var = type("V", (), {"value": "", "get": lambda self: self.value,
                                     "set": lambda self, v: setattr(self, "value", v)})()
    app.refresh_version_select_list = lambda: app.refresh_calls.append("list")
    app.refresh_version_sources = lambda select_path=None: app.refresh_calls.append("sources")
    app.refresh_installed = lambda: app.refresh_calls.append("installed")
    app.refresh_instances = lambda: app.refresh_calls.append("instances")
    app.refresh_local = lambda: app.refresh_calls.append("local")
    app._render_version_cards = lambda versions: None
    app._update_home_summary = lambda: None
    app._sync_game_dir = lambda: None
    app._log = lambda text: None
    app.refresh_calls = []
    return app


fabric_item = {
    "kind": "version",
    "name": "fabric-loader-0.20.1-26.4.1",
    "title": "fabric-loader-0.20.1-26.4.1",
    "subtitle": "26.4.1 · Fabric · 0.20.1 · 本地已安装",
    "path": "/game/versions/fabric-loader-0.20.1-26.4.1",
    "source_path": "/game",
    "loader": "fabric",
    "game_version": "26.4.1",
    "loader_version": "0.20.1",
}
vanilla_item = {
    "kind": "version",
    "name": "26.4.1",
    "title": "26.4.1",
    "subtitle": "26.4.1 · 本地已安装",
    "path": "/game/versions/26.4.1",
    "source_path": "/game",
    "loader": "vanilla",
    "game_version": "26.4.1",
    "loader_version": "",
}
modpack_item = {
    "kind": "modpack",
    "name": "cn-modpack-folder",
    "title": "自然需求整合包[1.21.11]-V4.0",
    "subtitle": "整合包 · Fabric",
    "path": "/game/instances/cn-modpack-folder",
    "source_path": "/game",
    "instance_id": "inst-cn",
    "loader": "fabric",
    "game_version": "26.4.1",
    "loader_version": "0.20.1",
}

app = make_app()
app.version_select_items = [fabric_item, vanilla_item, modpack_item]
rows = app._build_version_select_display_rows(app.version_select_items)
check(len(rows) == 3, f"3 个底层条目聚合为 3 行（Fabric / 原版 / 整合包）：{len(rows)}")

# 行内文本：游戏版本 + 加载器（含版本）
fabric_row = rows[0]
meta = app._version_select_row_meta_text(fabric_row)
check("26.4.1" in meta and "Fabric" in meta and "0.20.1" in meta,
      f"卡片第二行同时显示游戏版本与加载器版本：{meta}")
check("原版（无加载器）" in app._version_select_row_meta_text(rows[1]),
      "原版行明确标注「原版（无加载器）」")
detail = app._version_select_row_detail_text(fabric_row)
check("内部 ID：fabric-loader-0.20.1-26.4.1" in detail and "目录：" in detail,
      "卡片第三行给出内部版本 ID 与真实目录，便于核对底层 versions/ 未改动")

# 假控件下构建一行
FakeWidget.instances = []
orig_tk_frame, orig_tk_label, orig_ttk_button = gui_mod.tk.Frame, gui_mod.tk.Label, gui_mod.ttk.Button
gui_mod.tk.Frame = FakeWidget
gui_mod.tk.Label = FakeWidget
gui_mod.ttk.Button = FakeWidget
app.version_select_inner = FakeWidget()
app._version_select_row_image = lambda row, size=36: None
try:
    entry = app._build_version_select_row(0, fabric_row)
finally:
    gui_mod.tk.Frame, gui_mod.tk.Label, gui_mod.ttk.Button = orig_tk_frame, orig_tk_label, orig_ttk_button

buttons = [w for w in FakeWidget.instances if w.kwargs.get("text") in ("设置", "删除")]
check(sorted(b.kwargs["text"] for b in buttons) == ["删除", "设置"], "每行右侧同时有「设置」「删除」两个按钮")
check(all(callable(b.kwargs.get("command")) for b in buttons), "行内按钮都绑定了命令回调")
labels = [w for w in FakeWidget.instances if "text" in w.kwargs]
check(any("0.20.1" in str(w.kwargs.get("text")) for w in labels),
      "卡片行文本里能看到加载器版本（不是空行）")
frame = entry["frame"]
check("<Button-1>" in frame.bindings and "<Double-Button-1>" in frame.bindings,
      "整行 Frame 绑定了单击选中与双击启动")
check(frame.packed and frame.packed[0][1].get("fill") == "x", "行以 fill=x 占满列表宽度（不被裁切）")
check(entry["settings"].kwargs["text"] == "设置" and entry["delete"].kwargs["text"] == "删除",
      "行结构字典回传设置/删除控件引用")

# 图标尺寸：36px（r7.5 安全尺寸不回退）
icon_src = slice_src(gui_src, "def _version_select_row_image", "def _selected_version_select_row")
check("size: int = 36" in icon_src, "行图标默认尺寸 36px（与 r7.5 安全尺寸一致）")
check("width=36, height=36" in gui_src, "行内图标 Label 固定 36×36，避免拉伸")

# ---------------- 3. 点击选中映射内部版本 ID ----------------
app2 = make_app()
app2.version_select_display_rows = app2._build_version_select_display_rows([fabric_item, vanilla_item])
picked = app2._select_version_select_row(0)
check(picked is not None and picked["primary"]["name"] == "fabric-loader-0.20.1-26.4.1",
      "点击第 0 行后选中项映射到底层内部版本 ID")
check(app2.version_select_selected_index == 0, "选中索引被记录，用于高亮与后续操作")
selected_item = app2._selected_version_select_item()
check(selected_item is not None and selected_item["name"] == "fabric-loader-0.20.1-26.4.1",
      "_selected_version_select_item 返回内部版本条目（启动时用它解析主类）")
check(app2._select_version_select_row(99) is None, "越界行索引不会误选中，返回 None")
# 双击 → 应用选择 → 写入 version_var 内部 ID
applied: list[str] = []
app2._apply_version_select_selection = lambda: applied.append(app2._selected_version_select_item()["name"])
app2._apply_version_select_row(1)
check(applied == ["26.4.1"], "双击行会走选择并回到首页，写入的是该行内部版本 ID")

# ---------------- 4. 设置：只对当前条目生效 ----------------
app3 = make_app({"instances": [{"id": "inst-a", "name": "A", "game_directory": "/game"}],
                 "active_instance_id": "inst-a", "version_profiles": {}})
keys_version = app3._version_profile_keys(fabric_item)
keys_same_dir = app3._version_profile_keys({**vanilla_item})
keys_instance = app3._version_profile_keys({**modpack_item})
check(keys_version[0] == "/game/versions/fabric-loader-0.20.1-26.4.1", "版本条目的配置键是它自己的版本目录")
check(keys_same_dir[0] == "/game/versions/26.4.1", "同一游戏目录下的不同版本得到不同配置键（不再共享一份）")
check(keys_version[0] != keys_same_dir[0], "同目录多版本配置互不覆盖（r7.7 关键修复）")
check(keys_instance[0] == "instance:inst-cn", "实例/整合包条目的配置键是 instance:<id>")
check("/game" in keys_version, "旧 r7.6 游戏目录键仍在候选末尾，老配置仍可读")

opened: list[dict] = []
app4 = make_app()
app4.version_select_display_rows = app4._build_version_select_display_rows([fabric_item, vanilla_item])
app4._open_version_settings_dialog = lambda item: opened.append(item)
app4._open_version_settings_for_row(1)
check(len(opened) == 1 and opened[0]["name"] == "26.4.1",
      "行内「设置」只打开被点击那一行的版本设置（不打开空选择/错误版本）")
check(app4.version_select_selected_index == 1, "点「设置」同时把该行设为选中，上下文一致")

# 启动参数按实例解析
app5 = make_app({"instances": [{"id": "inst-a", "name": "A", "game_directory": "/game"}],
                 "active_instance_id": "inst-a",
                 "version_profiles": {"instance:inst-a": {"memory_mb": 8192}}})
key, prof = app5._launch_profile_for("/game", "26.4.1")
check(key == "instance:inst-a" and prof.get("memory_mb") == 8192,
      "启动时优先取当前实例的独立启动参数（内存等只对该实例生效）")
app5b = make_app({"instances": [], "version_profiles": {}})
check(app5b._launch_profile_for("/game", "26.4.1") == ("", {}), "没有独立配置时返回空配置，行为与 r7.6 一致")

# ---------------- 5. 删除：确认 / 目录删除 / 取消 / 刷新 / 保留一个 ----------------
original_askyesnocancel = gui_mod.messagebox.askyesnocancel
original_askyesno = gui_mod.messagebox.askyesno
original_showwarning = gui_mod.messagebox.showwarning
original_save_config = gui_mod.cfg_mod.save_config
gui_mod.cfg_mod.save_config = lambda *args, **kwargs: ""

# 5.1 取消：不删目录、不动配置
with tempfile.TemporaryDirectory() as tmp:
    game_dir = os.path.join(tmp, "game")
    version_dir = os.path.join(game_dir, "versions", "fabric-loader-0.20.1-26.4.1")
    os.makedirs(version_dir)
    app6 = make_app({"instances": [], "version_profiles": {}})
    cancel_item = dict(fabric_item, path=version_dir, source_path=game_dir)
    app6.version_select_display_rows = [
        {"kind": "version", "type_label": "Fabric", "title": "26.4.1 · Fabric 0.20.1",
         "items": [cancel_item], "primary": cancel_item},
        {"kind": "version", "type_label": "原版", "title": "26.4.1",
         "items": [dict(vanilla_item)], "primary": dict(vanilla_item)},
    ]
    gui_mod.messagebox.askyesnocancel = lambda *args, **kwargs: None
    try:
        ok = app6._delete_version_select_row(0)
    finally:
        gui_mod.messagebox.askyesnocancel = original_askyesnocancel
    check(ok is False and os.path.isdir(version_dir), "删除弹窗点「取消」时目录与配置都不改动")
    check(app6.refresh_calls == [], "取消时不会触发刷新（无副作用）")
    texts: list[str] = []

    def fake_confirm(*args, **kwargs):
        texts.append(" ".join(str(a) for a in args))
        return True

    gui_mod.messagebox.askyesnocancel = fake_confirm
    try:
        app6._delete_version_select_row(0)
    finally:
        gui_mod.messagebox.askyesnocancel = original_askyesnocancel
    joined = " ".join(texts)
    check("删除" in joined and "目录" in joined, "确认弹窗文案明确提示会处理该版本目录")
    check("backup" in joined and "取消" in joined, "版本删除弹窗给出备份/取消选项，避免误删真实游戏文件")

# 5.2 实例：确认后目录与记录一起消失，刷新与选中态正确
with tempfile.TemporaryDirectory() as tmp:
    data_dir = os.path.join(tmp, "launcher")
    inst_dir = os.path.join(data_dir, "instances", "我的整合包实例")
    os.makedirs(inst_dir)
    os.makedirs(os.path.join(inst_dir, "mods"))
    with open(os.path.join(inst_dir, "mods", "a.jar"), "wb") as f:
        f.write(b"jar")
    app7 = make_app({
        "instances": [
            {"id": "p1", "name": "我的整合包实例", "game_directory": inst_dir},
            {"id": "p2", "name": "另一个实例", "game_directory": os.path.join(data_dir, "instances", "b")},
        ],
        "active_instance_id": "p1",
        "version_profiles": {},
    })
    inst_item = {
        "kind": "instance", "name": "我的整合包实例", "title": "我的整合包实例",
        "path": inst_dir, "instance_id": "p1", "source_path": data_dir,
        "loader": "fabric", "game_version": "26.4.1",
    }
    other_item = {"kind": "version", "name": "26.4.1", "path": "/other/26.4.1"}
    app7.version_select_display_rows = [
        {"kind": "instance", "type_label": "实例", "title": "我的整合包实例",
         "items": [inst_item], "primary": inst_item},
        {"kind": "version", "type_label": "原版", "title": "26.4.1",
         "items": [other_item], "primary": other_item},
    ]
    confirm_texts: list[str] = []

    def fake_askyesno(*args, **kwargs):
        confirm_texts.append(" ".join(str(a) for a in args))
        return True

    gui_mod.messagebox.askyesno = fake_askyesno
    try:
        ok = app7._delete_version_select_row(0)
    finally:
        gui_mod.messagebox.askyesno = original_askyesno
    check(ok is True, "实例行确认删除返回成功")
    check(not os.path.exists(inst_dir), "确认后该实例目录（含 mods）被真实删除")
    check(all(i.get("id") != "p1" for i in app7.cfg["instances"]), "实例记录同步移除，不留死条目")
    check(app7.cfg.get("active_instance_id") == "p2", "删除活动实例后自动切到剩余实例")
    check(bool(confirm_texts) and "目录内容" in " ".join(confirm_texts),
          "实例删除弹窗明确写出「删除该实例及其目录内容」")
    check(app7.version_select_selected_index == 0 and app7.refresh_calls,
          "删除后清空旧选中并刷新列表/来源/已安装版本")
    check("list" in app7.refresh_calls and "sources" in app7.refresh_calls,
          "删除后列表与左侧来源都会刷新")

# 5.3 至少保留一个可用实例
warned: list[str] = []
gui_mod.messagebox.showwarning = lambda *args, **kwargs: warned.append(" ".join(str(a) for a in args))
app8 = make_app({"instances": [], "version_profiles": {}})
only_item = {"kind": "version", "name": "26.4.1", "path": "/game/versions/26.4.1"}
app8.version_select_display_rows = [
    {"kind": "version", "type_label": "原版", "title": "26.4.1", "items": [only_item], "primary": only_item},
]
ok_last = app8._delete_version_select_row(0)
gui_mod.messagebox.showwarning = original_showwarning
check(ok_last is False and warned and "至少保留一个" in " ".join(warned),
      "删除最后一条时给出「至少保留一个」明确提示，不是静默失败")

# 5.4 删除最后一个实例记录时只提示、不清空记录（避免无实例可用）
gui_mod.cfg_mod.save_config = lambda *args, **kwargs: ""
with tempfile.TemporaryDirectory() as tmp:
    d = os.path.join(tmp, "instances", "only")
    os.makedirs(d)
    app9 = make_app({"instances": [{"id": "only", "name": "唯一实例", "game_directory": d}],
                     "active_instance_id": "only", "version_profiles": {}})
    only_inst = {"kind": "instance", "name": "唯一实例", "title": "唯一实例", "path": d,
                 "instance_id": "only", "source_path": tmp}
    app9.version_select_display_rows = [
        {"kind": "instance", "type_label": "实例", "title": "唯一实例", "items": [only_inst], "primary": only_inst},
        {"kind": "version", "type_label": "原版", "title": "26.4.1", "items": [other_item], "primary": other_item},
    ]
    gui_mod.messagebox.askyesno = lambda *args, **kwargs: True
    try:
        app9._delete_version_select_row(0)
    finally:
        gui_mod.messagebox.askyesno = original_askyesno
    check(len(app9.cfg["instances"]) == 1, "最后一个实例记录被保留（不允许清空实例列表）")

# 5.5 禁止删除启动器关键目录
blocked = app9._version_delete_blocked_reason(gui_mod.cfg_mod.project_root())
check(bool(blocked) and "禁止删除" in blocked, "关键目录（工程目录）有删除护栏，返回明确原因")

# ---------------- 6. 中文名称：UTF-8 / GBK 都不乱码 ----------------
from launcher import local_versions as lv  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    game_dir = os.path.join(tmp, "game")
    os.makedirs(os.path.join(game_dir, "versions"))
    # 根目录整合包（GBK 编码 manifest）
    with open(os.path.join(game_dir, "modrinth.index.json"), "wb") as f:
        f.write(json.dumps({"name": "自然需求整合包[1.21.11]-V4.0", "versionId": "26.4.1"},
                           ensure_ascii=False).encode("gbk"))
    entries_gbk = lv.scan_folder(game_dir)
    modpacks = [e for e in entries_gbk if e["kind"] == "modpack"]
    check(modpacks and modpacks[0]["title"] == "自然需求整合包[1.21.11]-V4.0",
          "GBK 编码的整合包名称读取后仍是正确中文")
    # instances/<中文目录> 用 UTF-8 instance.json
    inst_dir = os.path.join(game_dir, "instances", "我的世界整合")
    os.makedirs(inst_dir)
    with open(os.path.join(inst_dir, "instance.json"), "w", encoding="utf-8") as f:
        json.dump({"name": "我的世界整合包"}, f, ensure_ascii=False)
    entries_utf8 = lv.scan_folder(game_dir)
    zh_inst = [e for e in entries_utf8 if e["kind"] == "instance"]
    check(zh_inst and zh_inst[0]["title"] == "我的世界整合包", "UTF-8 中文实例名读取正确")
    app_zh = make_app()
    zh_rows = app_zh._build_version_select_display_rows(entries_utf8)
    zh_titles = [r["title"] for r in zh_rows]
    check("我的世界整合包" in zh_titles, f"卡片行标题使用中文名称而不是目录拼音：{zh_titles}")
    check(all("fabric-loader" not in t or "Fabric" in t for t in zh_titles),
          "卡片行不会把 fabric-loader 内部编号当作唯一显示名")

# ---------------- 7. 左侧入口保留 ----------------
check("self.version_source_listbox" in panel_src, "左侧文件夹列表仍在")
check("self.version_source_path_var" in panel_src, "左侧当前文件夹路径显示仍在")
check("command=self._add_version_folder" in panel_src, "左侧「添加已有文件夹」入口仍在")
check("command=self.on_import_modpack" in panel_src, "左侧「导入整合包 / 实例」入口仍在")

# ---------------- 8. 构建标识 ----------------
stamp = gui_mod.build_stamp()
check(re.fullmatch(r"r\d+\.\d+(\.\d+)? · [0-9a-f]{8}", stamp) is not None,
      f"build_stamp() 形如 r7.9.x · 8 位短哈希（r7.7 起同一格式，热修允许三位版本）：{stamp}")
check(stamp.startswith(gui_mod.APP_RELEASE + " · "),
      f"build_stamp() 与 APP_RELEASE 一致：{stamp} / {gui_mod.APP_RELEASE}")
check("root.title(f\"{LAUNCHER_NAME} · 构建 {build_stamp()}\")" in gui_src,
      "窗口标题栏显示构建标识（用户打开即可判断是否新包）")
check("self.build_stamp_label.pack(side=\"right\"" in gui_src, "底栏右侧常驻构建标识标签，不挤占现有布局")
check("self.build_stamp_var = tk.StringVar(value=f\"构建 {build_stamp()}\")" in gui_src,
      "底栏构建标识文本与标题栏同源（同一个 build_stamp）")

# ---------------- 9. r7.6 / r7.5 能力不回退 ----------------
check("版本设置 / 详情" not in panel_src, "版本选择页底部仍未恢复旧「版本设置 / 详情」按钮（r7.6 不回退）")
_home_entry_src = slice_src(gui_src, "def _open_home_version_settings",
                            "def _ensure_instance_for_folder")
check("def _open_home_version_settings" in gui_src
      and "_open_version_settings_dialog(item)" in _home_entry_src,
      "首页版本设置仍复用同一个详情弹窗（r7.6 不回退；r7.9 起直接传 item 打开）")
check("def _version_group_key(version" in gui_src, "版本下载页静态分组键仍存在（r7.6 命名冲突修复不回退）")
check("def _version_select_group_key(self, item: dict)" in gui_src
      and "def _version_group_key(version_or_type: dict | str | None) -> str:" in gui_src,
      "版本选择页用自己的 _version_select_group_key，与下载页静态 _version_group_key 不同名（不互相覆盖）")
check("import_world_zip(" in gui_src, "世界导入仍统一走 import_world_zip()（r7.6 不回退）")
check("36" in icon_src and "size: int = 36" in icon_src, "图标 36px 安全尺寸保留（r7.5 不回退）")
check("def _on_mousewheel" in gui_src, "全局滚轮处理仍在（r7.3 导航/滚动修复不回退）")
for banned in ("#8b5a2b", "#B4554A", "#4F8A5B", "#2C3A30"):
    check(banned.lower() not in gui_src.lower(), f"gui.py 未重新引入禁用配色 {banned}")

gui_mod.cfg_mod.save_config = original_save_config

print(f"\nUI19.30 r7.7 实例列表卡片行测试：PASS={PASS} FAIL={FAIL}")
if __name__ == "__main__":
    raise SystemExit(0 if FAIL == 0 else 1)
