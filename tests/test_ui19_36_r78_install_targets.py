# -*- coding: utf-8 -*-
"""UI19.36 r7.8 在线资源安装归属（显式目标 / 真实落盘目录 / 同名处理）测试。

对应需求：
- 点条目 → 必须显式选目标游戏版本/实例 → 界面显示真实落盘目录 → 才允许安装；
- 未选则禁用并提示；未安装的版本明确提示“先装版本”，不写默认目录；
- 同名文件覆盖/改名；mods / resourcepacks / shaderpacks / datapacks /
  saves / skins / modpacks 全覆盖。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

from launcher import config as cfg_mod  # noqa: E402
from launcher import install_targets as it  # noqa: E402

PASS = 0
FAIL = 0


def check(cond, label):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {label}")
    else:
        FAIL += 1
        print(f"FAIL - {label}")


TMP = tempfile.mkdtemp(prefix="r78-target-")
ROOT = os.path.join(TMP, "游戏版本")
cfg = {"active_instance_id": "default",
       "instances": [{"id": "default", "name": "默认实例", "game_directory": ""}],
       "download": {"install_game_dir": ROOT}}
os.makedirs(os.path.join(ROOT, "versions", "26.4.1"), exist_ok=True)
with open(os.path.join(ROOT, "versions", "26.4.1", "26.4.1.json"), "w", encoding="utf-8") as f:
    json.dump({"id": "26.4.1"}, f)
inst = cfg["instances"][0]
target = it.target_for_instance(cfg, inst)

print("== 1. 未选目标 → 拒绝并给中文提示（绝不写默认目录）==")
ok, reason = it.validate_target(None, "mods")
check(ok is False and "请先选择" in reason, f"未选目标被拒绝：{reason}")
check(it.resolve_dir(None, "mods") == "", "未选目标时落盘目录为空（不会回落到默认目录）")
check("未选择" in it.describe_target(None, "mods"),
      "界面文案明确显示「安装目标：未选择｜…不会默认写入任何目录」")

print("== 2. 七类资源的落盘目录 ==")
expected = {
    "mods": "mods",
    "resourcepacks": "resourcepacks",
    "shaderpacks": "shaderpacks",
    "skins": "skins",
    "modpacks": "",
    "saves": "saves",
    "datapacks": os.path.join("saves", "我的世界", "datapacks"),
}
check(set(it.RESOURCE_SUBDIRS) >= set(expected),
      f"覆盖 7 类资源目录：{sorted(it.RESOURCE_SUBDIRS)}")
for kind, sub in expected.items():
    got = it.resolve_dir(target, kind, "我的世界" if kind == "datapacks" else "")
    want = os.path.join(target["game_dir"], sub) if sub else target["game_dir"]
    check(os.path.normpath(got) == os.path.normpath(want),
          f"{kind} → {got}")
check(all(k in it.RESOURCE_DIR_NOTES for k in it.RESOURCE_SUBDIRS),
      "每类资源都有中文落点说明（界面可解释）")
table = it.path_table(target)
check(len(table) >= 7 and all(len(row) == 2 for row in table),
      "path_table 给出 (类型, 目录) 对照表")

print("== 3. 未安装版本 → 明确提示，不创建目录 ==")
ghost = {"kind": "version", "name": "1.99.9", "title": "1.99.9", "loader": "fabric",
         "source_path": ROOT, "game_version": "1.99.9",
         "game_dir": os.path.join(ROOT, "instances", "1_99_9"),
         "install_root": ROOT, "version_id": "1.99.9", "label": "版本 · 1.99.9"}
ok, reason = it.validate_target(ghost, "mods")
check(ok is False and "未安装" in reason, f"未安装版本被拒绝：{reason}")
check(not os.path.isdir(os.path.join(ROOT, "versions", "1_99_9")),
      "★ 校验阶段不创建任何版本/实例目录")

print("== 4. 数据包必须选存档 ==")
ok, reason = it.validate_target(target, "datapacks")
check(ok is False and "存档" in reason, f"未选存档被拒绝：{reason}")
world_dir = os.path.join(target["game_dir"], "saves", "我的世界")
os.makedirs(world_dir, exist_ok=True)
with open(os.path.join(world_dir, "level.dat"), "wb") as f:
    f.write(b"level")     # 真实存档目录一定带 level.dat，list_saves 据此识别
saves = it.list_save_names(target)
check("我的世界" in saves, f"能列出实例下的存档：{saves}")
ok, reason = it.validate_target(target, "datapacks", "我的世界")
check(ok is True, "选了有效存档后允许安装")
ok, reason = it.validate_target(target, "datapacks", "不存在的存档")
check(ok is False and "不在" in reason, f"存档名无效被拒绝：{reason}")
check(it.resolve_dir(target, "datapacks", "我的世界").endswith(
    os.path.join("saves", "我的世界", "datapacks")), "数据包落到 saves/<存档>/datapacks")

print("== 5. 同名文件：覆盖 / 改名 / 询问 ==")
mods_dir = it.resolve_dir(target, "mods")
os.makedirs(mods_dir, exist_ok=True)
plan = it.plan_file_write(mods_dir, "sodium-0.6.9.jar")
check(plan["action"] == "new", "无同名文件 → 直接写入")
open(os.path.join(mods_dir, "sodium-0.6.9.jar"), "wb").write(b"x")
plan = it.plan_file_write(mods_dir, "sodium-0.6.9.jar", it.CONFLICT_RENAME)
check(plan["action"] == "rename" and plan["final_name"] == "sodium-0.6.9_1.jar",
      f"★ 同名默认改名：{plan['final_name']}（不静默丢弃/覆盖）")
plan = it.plan_file_write(mods_dir, "sodium-0.6.9.jar", it.CONFLICT_OVERWRITE)
check(plan["action"] == "overwrite" and plan["final_name"] == "sodium-0.6.9.jar",
      "选择覆盖时为 overwrite")
plan = it.plan_file_write(mods_dir, "sodium-0.6.9.jar", it.CONFLICT_ASK)
check(plan["action"] == "ask", "选择询问时为 ask（由界面弹窗决定）")
check(it.unique_name(mods_dir, "sodium-0.6.9.jar") == "sodium-0.6.9_1.jar",
      "unique_name 生成 _1 后缀")

print("== 6. 版本目标自动对应独立实例 ==")
v = {"kind": "version", "name": "26.4.1", "title": "26.4.1", "loader": "fabric",
     "source_path": ROOT, "game_version": "26.4.1"}
tv = it.target_for_version(cfg, v)
check(tv["kind"] == "version" and tv["game_dir"] != ROOT,
      "版本目标的运行目录不是安装根（版本隔离）")
check(tv["game_dir"].replace("\\", "/").endswith("instances/26_4_1"),
      f"落盘目录按版本 slug：{tv['game_dir']}")
check(tv["new_instance"] is True, "首次解析该版本 → 需要新建实例")
created = it.ensure_version_instance(cfg, "26.4.1", install_root=ROOT, loader="fabric",
                                     name="26.4.1", create=True, make_active=True)
check(created["created"] is True and os.path.isdir(created["game_dir"]),
      "点「安装」才真正建目录（预演不落盘）")
tv2 = it.target_for_version(cfg, v)
check(tv2["new_instance"] is False, "★ 再次解析复用已绑定实例（不重复建目录）")
check(cfg["active_instance_id"] == tv2["instance_id"],
      "安装后活动实例切到该版本实例（启动即用该目录）")
ok, reason = it.validate_target(tv2, "mods", check_writable=True)
check(ok is True, "已安装版本 + 可写目录 → 允许安装")
check(it.resolve_dir(tv2, "mods") == os.path.join(tv2["game_dir"], "mods"),
      "模组落在该版本实例自己的 mods/")

print("== 7. gui 接线（安装向导 + 未选禁用）==")
with open(os.path.join(ROOT_DIR, "launcher", "gui.py"), encoding="utf-8") as f:
    gui = f.read()
check("def _open_install_wizard" in gui, "存在安装向导 _open_install_wizard")
check("def _install_target_candidates" in gui, "存在目标候选 _install_target_candidates")
wizard = gui[gui.index("def _open_install_wizard"):]
wizard = wizard[:wizard.index("\n    def ", 10)]
check("Combobox" in wizard, "向导里用下拉框选目标版本")
check("state=\"disabled\"" in wizard or "state='disabled'" in wizard,
      "★ 未选目标时安装按钮 disabled")
check("resolve_dir" in wizard or "_instance_target" in wizard or "_version_target" in wizard,
      "向导实时显示真实落盘目录")
check("CONFLICT_" in wizard or "同名" in wizard, "向导提供同名文件处理选项")
install_src = gui[gui.index("def _install_online_resource"):]
install_src = install_src[:install_src.index("\n    def ", 10)]
check("install_targets.validate_target(" in install_src,
      "★ 安装函数第一步就校验目标（无目标直接拒绝）")
check(install_src.index("validate_target(") < install_src.index("os.makedirs("),
      "★ 校验在 makedirs 之前（不会先建目录再报错）")
check("install_targets.resolve_dir(target, key, save_name)" in install_src,
      "落盘目录由解析器统一计算（不拼接硬编码路径）")
check("筛选" in gui[gui.index("def _online_filter_values"):][:1200],
      "筛选条件说明与安装目标区分（筛选≠安装目标）")

print()
print(f"UI19.36 r7.8 安装归属测试：PASS={PASS} FAIL={FAIL}")
sys.exit(1 if FAIL else 0)
