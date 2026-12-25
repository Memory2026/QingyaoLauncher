# -*- coding: utf-8 -*-
"""UI19.29 r7.6：模组在线安装筛选、资源拖拽路由、世界 ZIP 与中文 ZIP 编码。

云主机无显示服务器时只做源码断言、object.__new__ mock 和临时文件系统测试。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import zipfile
from types import SimpleNamespace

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
localfiles_src = read("launcher/localfiles.py")
resource_import_src = read("launcher/resource_import.py")

# ---------- 静态结构：在线筛选、详情入口、滚轮、拖拽分区 ----------
for token in [
    "def _online_install_context",
    "def _normalize_game_version_loader",
    "def _bind_online_inner_wheel",
    "def _handle_resource_drop_paths",
    "def _copy_dropped_path",
    "def _import_world_folder_path",
    "def _open_resource_link",
    'text="详情 / 来源"',
    'drop_kind="datapacks"',
    'drop_kind="resourcepacks"',
    'drop_kind="shaderpacks"',
    'drop_kind="saves"',
    'drop_kind="skins"',
    "saves/<世界>/datapacks",
]:
    check(token in gui_src, f"gui.py 包含 {token}")

check("_decode_zip_member_name" in localfiles_src, "localfiles.py 包含 ZIP 文件名编码兜底")
check('"gbk", "cp936"' in localfiles_src, "ZIP 无 UTF-8 标志时尝试 GBK/CP936 解码")
check("localfiles.import_world_zip(" in resource_import_src,
      "资源迁移向导的世界 ZIP 走 import_world_zip，不原样复制到 saves")

from launcher import gui as gui_mod  # noqa: E402
from launcher import localfiles  # noqa: E402
from launcher import resource_import  # noqa: E402

gui_mod.messagebox.showinfo = lambda *args, **kwargs: None
gui_mod.messagebox.showerror = lambda *args, **kwargs: None
gui_mod.messagebox.showwarning = lambda *args, **kwargs: None


def make_app() -> gui_mod.LauncherApp:
    app = object.__new__(gui_mod.LauncherApp)
    app.cfg = {"instances": [], "active_instance_id": "default"}
    app.diag = SimpleNamespace(stage=lambda *args, **kwargs: None)
    app.refresh_resource_category = lambda key: None
    app.refresh_local = lambda: None
    app.refresh_resources = lambda: None
    app.refresh_version_sources = lambda *args, **kwargs: None
    app._update_home_summary = lambda: None
    return app


# ---------- 在线安装上下文：页面 MC/加载器筛选优先于旧上下文 ----------
app = make_app()
app._mod_update_context = lambda: ("/game", "26.4.1", "fabric")
app._online_browser_state = {
    "mods": {
        "mc_var": SimpleNamespace(get=lambda: "1.20.1"),
        "loader": "forge",
    }
}
ctx = app._online_install_context("mods")
check(ctx == ("/game", "1.20.1", "forge"), "在线安装优先使用浏览器内 MC 版本与加载器筛选")

app._online_browser_state["mods"]["loader"] = "all"
ctx = app._online_install_context("mods")
check(ctx == ("/game", "1.20.1", "fabric"), "加载器筛选为 all 时回退当前实例加载器")

app._online_browser_state["mods"]["mc_var"] = SimpleNamespace(get=lambda: "  ")
ctx = app._online_install_context("mods")
check(ctx == ("/game", "26.4.1", "fabric"), "MC 筛选为空时回退当前版本上下文")

# ---------- 内部 loader ID 归一化 ----------
gv, loader = app._normalize_game_version_loader("fabric-loader-0.20.1-26.4.1", "")
check(gv == "26.4.1" and loader == "fabric", "fabric-loader 内部 ID 归一化为 26.4.1/Fabric")
gv, loader = app._normalize_game_version_loader("26.4.1", "")
check(gv == "26.4.1" and loader == "", "原版版本号保持不变，加载器留空由上下文决定")

# ---------- 内层滚轮递归绑定子控件 ----------
class FakeWidget:
    def __init__(self, children=()):
        self.bound = []
        self.children = list(children)

    def bind(self, event, handler):
        self.bound.append(event)

    def winfo_children(self):
        return self.children


inner = FakeWidget([FakeWidget(), FakeWidget([FakeWidget()])])
canvas = FakeWidget()
app._bind_online_inner_wheel(inner, canvas)
check(inner.bound == ["<MouseWheel>"], "内层容器绑定 MouseWheel")
check(all(child.bound == ["<MouseWheel>"] for child in inner.winfo_children()),
      "内层卡片直接子控件绑定 MouseWheel")
check(all(grand.bound == ["<MouseWheel>"] for child in inner.winfo_children() for grand in child.winfo_children()),
      "内层卡片深层子控件也绑定 MouseWheel")

# ---------- 中文 ZIP 文件名 GBK 兜底 ----------
tmp = tempfile.mkdtemp(prefix="r76_zip_encoding_")
try:
    raw_name = "中文世界/level.dat".encode("gbk")
    fake_member = SimpleNamespace(filename=raw_name.decode("cp437"), flag_bits=0)
    decoded_name = localfiles._decode_zip_member_name(fake_member)
    check(decoded_name == "中文世界/level.dat", "无 UTF-8 标志的 GBK 条目名可解码为中文")

    zip_path = os.path.join(tmp, "utf8_name.zip")
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("中文世界/level.dat", b"LEVEL")
    out_dir = os.path.join(tmp, "extracted")
    top = localfiles._safe_extract_zip(zip_path, out_dir)
    extracted = os.path.join(out_dir, "中文世界", "level.dat")
    check(os.path.isfile(extracted), "UTF-8 中文 ZIP 可正常解压")
    check(top == ["中文世界"], "解压顶层条目名使用中文目录名")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------- 世界 ZIP 导入：资源迁移向导 ----------
tmp = tempfile.mkdtemp(prefix="r76_world_import_")
try:
    game_dir = os.path.join(tmp, "game")
    saves_dir = os.path.join(game_dir, "saves")
    os.makedirs(saves_dir, exist_ok=True)
    world_zip = os.path.join(tmp, "dropworld.zip")
    with zipfile.ZipFile(world_zip, "w") as zf:
        zf.writestr("level.dat", b"DATA")
        zf.writestr("region/r.0.0.mca", b"REGION")
    report = resource_import.import_items(
        [{"category": "saves", "path": world_zip, "name": "dropworld.zip"}],
        game_dir,
    )
    imported = report.get("imported", [])
    check(len(imported) == 1 and imported[0].get("action") == "world_import",
          "资源迁移向导将 saves ZIP 标记为 world_import")
    check(os.path.isfile(os.path.join(saves_dir, "dropworld", "level.dat")),
          "世界 ZIP 解压并定位 level.dat 后复制到 saves/dropworld")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------- GUI 拖放路由：世界 ZIP / 数据包 / 资源包 ----------
tmp = tempfile.mkdtemp(prefix="r76_drop_route_")
try:
    game_dir = os.path.join(tmp, "game")
    saves_dir = os.path.join(game_dir, "saves")
    os.makedirs(saves_dir, exist_ok=True)

    world_zip = os.path.join(tmp, "dropworld.zip")
    with zipfile.ZipFile(world_zip, "w") as zf:
        zf.writestr("level.dat", b"DATA")
    app._current_game_dir = lambda: game_dir
    app._handle_resource_drop_paths("saves", [world_zip])
    check(os.path.isfile(os.path.join(saves_dir, "dropworld", "level.dat")),
          "地图面板拖入 ZIP 后自动导入 saves")

    save_dir = os.path.join(saves_dir, "MyWorld")
    os.makedirs(save_dir, exist_ok=True)
    with open(os.path.join(save_dir, "level.dat"), "wb") as f:
        f.write(b"DATA")
    dp_zip = os.path.join(tmp, "datapack.zip")
    with zipfile.ZipFile(dp_zip, "w") as zf:
        zf.writestr("pack.mcmeta", b"{}")
    gui_mod.filedialog.askdirectory = lambda **kwargs: save_dir
    app._handle_resource_drop_paths("datapacks", [dp_zip])
    check(os.path.isfile(os.path.join(save_dir, "datapacks", "datapack.zip")),
          "数据包拖入后写入所选世界存档的 datapacks 目录")

    rp_zip = os.path.join(tmp, "resourcepack.zip")
    with zipfile.ZipFile(rp_zip, "w") as zf:
        zf.writestr("pack.mcmeta", b"{}")
    app._handle_resource_drop_paths("resourcepacks", [rp_zip])
    check(os.path.isfile(os.path.join(game_dir, "resourcepacks", "resourcepack.zip")),
          "资源包拖入后复制到当前实例 resourcepacks")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\nUI19.29 r7.6 模组/资源/拖拽/ZIP 专项：PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
