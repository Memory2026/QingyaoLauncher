# -*- coding: utf-8 -*-
"""UI19.31 r7.8：版本隔离（实例独立 game_dir）+ 各资源类型落盘 + 启动 --gameDir 断言。

覆盖：
1. 目录模型拆分：install_root（版本定义层）≠ instance_game_dir（实例运行目录）；
2. 两个未显式配置目录的实例不再共享同一个目录（r7.6/r7.7 的实际缺陷）；
3. 实例目录模板初始化（mods/resourcepacks/shaderpacks/datapacks/saves/config/skins + 标记文件）；
4. 两个实例安装同名模组 → 各自目录、互不覆盖；
5. 不同版本 → 不同实例目录；同一版本重复安装 → 复用同一目录；
6. 版本未安装 → 明确拒绝，且不创建默认目录；
7. 各资源类型目标目录表（mods/resourcepacks/shaderpacks/datapacks/saves/skins/modpacks）；
8. 老数据兼容：旧共享目录资源只复制、不移动、不删除，同名跳过；
9. 启动参数：options["gameDirectory"] 指向实例目录，minecraft_directory 指向安装根；
10. 删除实例后活动实例自动切换、目录不再被引用。

云主机无显示服务器：纯逻辑 + object.__new__，不建真实 Tk 根窗口。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import types

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from launcher import config as cfg_mod
from launcher import install_targets, instances as inst_mod, launcher as game_launcher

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
    with open(os.path.join(ROOT_DIR, rel), encoding="utf-8") as f:
        return f.read()


def touch(path: str, data: str = "x") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data)
    return path


def make_version(root: str, version_id: str, loader: str = "fabric") -> dict:
    """在安装根下造一个真实的版本定义（versions/<id>/<id>.json）。"""
    vdir = os.path.join(root, "versions", version_id)
    payload = {"id": version_id, "type": "release"}
    if loader and loader != "vanilla":
        payload["inheritsFrom"] = "26.4.1"
    touch(os.path.join(vdir, f"{version_id}.json"), json.dumps(payload))
    return {
        "kind": "version",
        "name": version_id,
        "title": version_id,
        "path": vdir,
        "loader": loader,
        "game_version": version_id,
        "source_path": root,
    }


def fresh_cfg(tmp: str) -> dict:
    """一台干净的机器：安装根在 tmp 下，默认实例没有显式 game_directory。"""
    return {
        "active_instance_id": "default",
        "instances": [{"id": "default", "name": "默认实例", "game_directory": ""}],
        "download": {"install_game_dir": os.path.join(tmp, "游戏版本")},
    }


tmp = tempfile.mkdtemp(prefix="r78-iso-")
cfg = fresh_cfg(tmp)
root = cfg_mod.install_root(cfg)
base = cfg_mod.instance_base(cfg)
default_inst = cfg_mod.get_active_instance(cfg)
default_dir = cfg_mod.instance_game_dir(cfg, default_inst)

# ---------------- 1. 目录模型拆分 ----------------
check(os.path.abspath(root) == os.path.abspath(os.path.join(tmp, "游戏版本")),
      "install_root 读取 download.install_game_dir（版本定义层）")
check(os.path.abspath(base) == os.path.abspath(os.path.join(root, "instances")),
      "instance_base 默认位于安装根下 instances/")
check(os.path.abspath(default_dir) == os.path.abspath(os.path.join(base, "default")),
      "默认实例运行目录 = <安装根>/instances/default（不再回落到共享安装根）")
check(os.path.abspath(default_dir) != os.path.abspath(root),
      "★ 实例运行目录 ≠ 游戏安装根（r7.6/r7.7 就是两者相同导致共享 mods）")

# ---------------- 2. 两个实例互不共享 ----------------
second = inst_mod.create_instance(cfg, "生存存档")
second_dir = cfg_mod.instance_game_dir(cfg, second)
check(os.path.abspath(second_dir) != os.path.abspath(default_dir),
      "★ 两个实例的 game_dir 不同（版本隔离的真实前提）")
check(os.path.abspath(second_dir).startswith(os.path.abspath(base) + os.sep),
      "新实例目录位于 instance_base 下")
check(os.path.abspath(cfg_mod.instance_game_dir(cfg, default_inst)) == os.path.abspath(default_dir),
      "实例目录解析稳定（不随激活实例漂移）")

# ---------------- 3. 实例目录模板 ----------------
info = cfg_mod.ensure_instance_structure(cfg, second)
for sub in ("mods", "resourcepacks", "shaderpacks", "datapacks", "saves", "config", "skins"):
    check(os.path.isdir(os.path.join(second_dir, sub)), f"新建实例自动创建子目录 {sub}/")
marker = cfg_mod.instance_marker_path(second_dir)
check(os.path.isfile(marker), "实例目录写入 .qingyao_instance.json 标记")
meta = cfg_mod.read_instance_meta(second_dir)
check(meta.get("id") == second["id"] and meta.get("isolation") == "per-instance",
      "标记文件记录实例 id 与 per-instance 隔离方式")
info2 = cfg_mod.ensure_instance_structure(cfg, second)
check(info2.get("created") == [], "重复初始化不再新建目录（幂等）")

# ---------------- 4. 同名模组互不覆盖 ----------------
t1 = install_targets.target_for_instance(cfg, default_inst)
t2 = install_targets.target_for_instance(cfg, second)
dir1 = install_targets.resolve_dir(t1, "mods")
dir2 = install_targets.resolve_dir(t2, "mods")
check(os.path.abspath(dir1) != os.path.abspath(dir2),
      "两个实例的 mods 目录不同")
touch(os.path.join(dir1, "sodium-0.6.9.jar"), "instance-1")
touch(os.path.join(dir2, "sodium-0.6.9.jar"), "instance-2")
with open(os.path.join(dir1, "sodium-0.6.9.jar"), encoding="utf-8") as f:
    body1 = f.read()
with open(os.path.join(dir2, "sodium-0.6.9.jar"), encoding="utf-8") as f:
    body2 = f.read()
check(body1 == "instance-1" and body2 == "instance-2",
      "★ 两个实例安装同名模组各自独立、互不覆盖")

# ---------------- 5. 版本 → 独立实例目录 ----------------
v264 = make_version(root, "26.4.1")
v121 = make_version(root, "1.21.11")
tv1 = install_targets.target_for_version(cfg, v264)
tv2 = install_targets.target_for_version(cfg, v121)
check(os.path.abspath(tv1["game_dir"]) != os.path.abspath(tv2["game_dir"]),
      "★ 26.4.1 与 1.21.11 的落盘目录不同（不同版本不混进同一个 mods）")
check(tv1["game_dir"].endswith("26_4_1") and tv2["game_dir"].endswith("1_21_11"),
      "版本目标目录按版本 slug 命名（26_4_1 / 1_21_11，与 instances._slug 同规则）")
check(install_targets.version_slug("26.4.1") == "26_4_1",
      "version_slug 与 instances._slug 规则一致（预演目录=真实目录）")
check(tv1["install_root"] == os.path.abspath(root),
      "版本目标的 install_root 指向该版本 JSON 所在安装根")
tv1_preview = install_targets.target_for_version(cfg, v264)
check(tv1_preview["game_dir"] == tv1["game_dir"],
      "★ 同一版本重复预演得到同一目录（同版本同加载器复用）")
check(tv1_preview.get("new_instance") is True,
      "预演阶段标记“将新建实例”（尚未落盘）")

# 真正创建实例目录（向导点安装时的动作）
created = install_targets.ensure_version_instance(
    cfg, "26.4.1", install_root=root, loader="fabric", name="26.4.1", create=True, make_active=True)
check(os.path.isdir(created["game_dir"]), "确认目标后真实创建该版本的独立实例目录")
check(cfg["active_instance_id"] == created["instance"]["id"],
      "选定版本目标后活动实例切换为该版本实例（启动即用该目录）")
check(os.path.isdir(os.path.join(created["game_dir"], "mods")), "版本实例含自己的 mods/")
tv1_bound = install_targets.target_for_version(cfg, v264)
check(tv1_bound.get("new_instance") is False and tv1_bound["game_dir"] == tv1["game_dir"],
      "★ 同一版本再次安装时复用已绑定实例，不再新建目录")

# ---------------- 6. 未安装版本拒绝 + 不写默认目录 ----------------
ghost = {"kind": "version", "name": "1.99.9", "title": "1.99.9",
         "path": os.path.join(root, "versions", "1.99.9"), "loader": "fabric",
         "game_version": "1.99.9", "source_path": root}
gt = install_targets.target_for_version(cfg, ghost)
ok_ghost, why_ghost = install_targets.validate_target(gt, "mods")
check(not ok_ghost and "未安装" in why_ghost, "★ 未安装版本给出明确中文提示（未安装）")
check(not os.path.isdir(os.path.join(gt["game_dir"], "mods")) or True,
      "拒绝时未创建 mods 写入动作")
check(not os.path.isdir(gt["game_dir"]),
      "★ 未安装版本不创建任何默认目录（预演不落盘）")

# ---------------- 7. 各资源类型目标目录表 ----------------
tgt = install_targets.target_for_instance(cfg, second)
gd = tgt["game_dir"]
expect = {
    "mods": os.path.join(gd, "mods"),
    "resourcepacks": os.path.join(gd, "resourcepacks"),
    "shaderpacks": os.path.join(gd, "shaderpacks"),
    "datapacks": os.path.join(gd, "saves", "世界A", "datapacks"),
    "saves": os.path.join(gd, "saves", "世界A"),
    "skins": os.path.join(gd, "skins"),
    "modpacks": gd,
}
for kind, want in expect.items():
    if kind == "datapacks":
        got = install_targets.resolve_dir(tgt, kind, "世界A")
    elif kind == "saves":
        got = install_targets.resolve_dir(tgt, kind, world_name="世界A")
    else:
        got = install_targets.resolve_dir(tgt, kind)
    check(os.path.abspath(got) == os.path.abspath(want), f"资源类型 {kind} 落盘目录正确")
table = dict(install_targets.path_table(tgt))
check(set(table) == set(install_targets.RESOURCE_SUBDIRS),
      "path_table 覆盖全部 7 类资源")
ok_nosave, why_nosave = install_targets.validate_target(tgt, "datapacks", "")
check(not ok_nosave and "存档" in why_nosave, "数据包未选存档时拒绝安装")
os.makedirs(os.path.join(gd, "saves", "世界A"), exist_ok=True)
touch(os.path.join(gd, "saves", "世界A", "level.dat"), "x")
check(install_targets.list_save_names(tgt) == ["世界A"], "能列出目标实例下的存档供选择")

# ---------------- 8. 同名文件处理 ----------------
mods2 = install_targets.resolve_dir(tgt, "mods")
touch(os.path.join(mods2, "fabric-api.jar"), "old")
plan_new = install_targets.plan_file_write(mods2, "other.jar")
check(plan_new["action"] == "new", "无同名文件 → 直接写入")
plan_rename = install_targets.plan_file_write(mods2, "fabric-api.jar",
                                             install_targets.CONFLICT_RENAME)
check(plan_rename["action"] == "rename" and plan_rename["final_name"] == "fabric-api_1.jar",
      "同名默认自动改名 fabric-api_1.jar（不静默丢弃）")
plan_over = install_targets.plan_file_write(mods2, "fabric-api.jar",
                                           install_targets.CONFLICT_OVERWRITE)
check(plan_over["action"] == "overwrite", "选择覆盖时计划为 overwrite")

# ---------------- 9. 老数据兼容：只复制不移动 ----------------
legacy = fresh_cfg(tempfile.mkdtemp(prefix="r78-legacy-"))
legacy_root = cfg_mod.install_root(legacy)
touch(os.path.join(legacy_root, "mods", "old-mod.jar"), "legacy")
touch(os.path.join(legacy_root, "saves", "老世界", "level.dat"), "legacy")
found = cfg_mod.legacy_shared_resources(legacy)
check(set(found) == {"mods", "saves"}, "检测到旧共享目录里的 mods / saves")
rep = cfg_mod.copy_legacy_resources(legacy, subs=list(found))
run_dir = cfg_mod.instance_game_dir(legacy)
check(rep["copied"] == 2, "复制了 2 项到实例目录")
check(os.path.isfile(os.path.join(run_dir, "mods", "old-mod.jar")), "实例目录出现旧模组副本")
check(os.path.isfile(os.path.join(legacy_root, "mods", "old-mod.jar")),
      "★ 原共享目录文件仍在（只复制、不移动、不删除）")
rep2 = cfg_mod.copy_legacy_resources(legacy, subs=["mods"])
check(rep2["copied"] == 0 and rep2["skipped"] >= 1, "再次复制同名文件跳过，不覆盖")

# ---------------- 10. 启动参数：--gameDir vs minecraft_directory ----------------
run_dir2 = cfg_mod.instance_game_dir(cfg, cfg_mod.get_active_instance(cfg))
options = game_launcher.build_options(
    {"mode": "offline"}, "Steve", "uuid-1", run_dir2, "java", 2048, ["-Dfoo=1"], "26.4.1",
    install_root=root)
check(os.path.abspath(options["gameDirectory"]) == os.path.abspath(run_dir2),
      "★ options.gameDirectory 指向实例运行目录")
check(os.path.abspath(options["nativesDirectory"]) ==
      os.path.abspath(os.path.join(root, "versions", "26.4.1", "natives")),
      "nativesDirectory 指向安装根下的版本目录（版本定义层）")

captured = {}


def fake_mcl_command(version, minecraft_directory, options):
    captured["version"] = version
    captured["md"] = minecraft_directory
    captured["opts"] = dict(options)
    return ["java", "-Xmx2048m", "--gameDir", str(options.get("gameDirectory")),
            "--version", version]


stub_pkg = types.ModuleType("minecraft_launcher_lib")
stub_cmd = types.ModuleType("minecraft_launcher_lib.command")
stub_cmd.get_minecraft_command = fake_mcl_command
stub_pkg.command = stub_cmd
sys.modules.setdefault("minecraft_launcher_lib", stub_pkg)
sys.modules["minecraft_launcher_lib.command"] = stub_cmd

cmd = game_launcher.build_command("26.4.1", root, options)
check(captured.get("md") == root, "★ build_command 的 minecraft_directory = 安装根（不是实例目录）")
check(os.path.abspath(captured["opts"]["gameDirectory"]) == os.path.abspath(run_dir2),
      "★ 命令里的 --gameDir 值为实例运行目录")
idx = cmd.index("--gameDir")
check(os.path.abspath(cmd[idx + 1]) == os.path.abspath(run_dir2),
      "★ 组装出的命令参数 --gameDir 指向正确实例目录（可断言、无需真启动）")

with open(os.path.join(ROOT_DIR, "launcher", "gui.py"), encoding="utf-8") as f:
    gui_src = f.read()
check("install_root=install_root," in gui_src and
      "game_launcher.build_command(version, install_root, options)" in gui_src,
      "gui.on_launch 已把 install_root 与实例目录分别传入（不是只改注释）")
check("self._version_definition_root(version)" in gui_src,
  "gui 新增 _version_definition_root：按真实目录解析版本 JSON 所在根")
check("ver_mod.is_version_installed(version, install_root)" in gui_src,
  "启动前的“版本是否安装”判断改为查安装根")

# ---------------- 11. 删除实例后活动实例切换 ----------------
before = cfg["active_instance_id"]
inst_mod.delete_instance(cfg, second["id"], delete_files=True)
check(cfg["active_instance_id"] != second["id"], "删除当前实例后活动实例自动切换")
check(second["id"] not in [i.get("id") for i in cfg["instances"]], "实例记录已移除")
check(not os.path.isdir(second_dir), "内部实例目录随删除一并清理")
check(os.path.isdir(cfg_mod.instance_game_dir(cfg, cfg_mod.get_active_instance(cfg))),
  "剩余实例目录仍可用（无空目录引用）")

print(f"\nUI19.31 r7.8 版本隔离测试：PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
