"""实例（独立游戏目录）管理：新建 / 切换 / 删除。

r7.8 版本隔离（已落地，不是文案）：
- **实例 = 运行目录**：每个实例拥有唯一 ``game_directory``，其下有独立的
  mods / resourcepacks / shaderpacks / saves / config / skins；启动时 ``--gameDir``
  指向它，所以模组一定被游戏读到。
- **版本 = 定义层**：``<install_root>/versions/<版本>/<版本>.json`` 只描述版本本身。
- 两者分开解析（``config.install_root`` / ``config.instance_game_dir``），
  因此同一份游戏本体可以服务多个互不影响的实例；一个游戏版本首次被安装资源时
  会自动获得自己的独立实例目录（``install_targets.ensure_version_instance``）。
- 用户也可以把已有 .minecraft 目录显式选为实例目录（game_directory 指向它），
  这是唯一会与其他实例共享目录的显式声明。
"""
from __future__ import annotations

import os
import re
import shutil

from . import config as cfg_mod


def _slug(name: str, fallback: str = "instance") -> str:
    slug = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", (name or "").strip())
    return slug or fallback


def list_instances(cfg: dict) -> list[dict]:
    return cfg.get("instances", []) or []


def get_instance(cfg: dict, instance_id: str) -> dict | None:
    for inst in list_instances(cfg):
        if inst.get("id") == instance_id:
            return inst
    return None


def create_instance(cfg: dict, name: str, game_directory: str = "") -> dict:
    """新建实例并切换为当前实例。game_directory 为空时使用工程内 instances/<id>。"""
    base_id = _slug(name)
    existing = {i.get("id") for i in list_instances(cfg)}
    instance_id = base_id
    counter = 2
    while instance_id in existing:
        instance_id = f"{base_id}_{counter}"
        counter += 1
    inst = {
        "id": instance_id,
        "name": (name or instance_id).strip() or instance_id,
        "game_directory": os.path.abspath(game_directory) if game_directory else "",
    }
    cfg.setdefault("instances", []).append(inst)
    cfg["active_instance_id"] = instance_id
    cfg_mod.ensure_instance_dir(cfg, inst)
    # r7.8：新建实例立即按模板建好 mods/resourcepacks/shaderpacks/datapacks/saves/config/skins，
    # 并写入 .qingyao_instance.json 标记，避免出现「有实例记录但没有目录」的半成品。
    cfg_mod.ensure_instance_structure(cfg, inst)
    return inst


def set_active(cfg: dict, instance_id: str) -> bool:
    if get_instance(cfg, instance_id) is None:
        return False
    cfg["active_instance_id"] = instance_id
    return True


def delete_instance(cfg: dict, instance_id: str, delete_files: bool = False) -> bool:
    """删除实例记录。delete_files=True 时仅删除工程内 instances/<id> 目录。

    安全限制：若实例目录是用户手动选择的外部目录（如已有 .minecraft），
    即使 delete_files=True 也不删除其文件，只移除记录。
    """
    inst = get_instance(cfg, instance_id)
    if inst is None:
        return False
    if len(list_instances(cfg)) <= 1:
        raise ValueError("至少保留一个实例，不能删除最后一个实例。")

    if delete_files:
        game_dir = cfg_mod.instance_game_dir(cfg, inst)
        internal_roots = [
            os.path.abspath(cfg_mod.instance_base(cfg)),
            os.path.abspath(os.path.join(cfg_mod.project_root(), "instances")),
        ]
        abs_game = os.path.abspath(game_dir)
        for internal_root in internal_roots:
            try:
                inside = os.path.commonpath([internal_root, abs_game]) == internal_root
            except ValueError:
                inside = False
            if inside and os.path.isdir(abs_game):
                shutil.rmtree(abs_game, ignore_errors=True)
                break

    cfg["instances"] = [i for i in list_instances(cfg) if i.get("id") != instance_id]
    if cfg.get("active_instance_id") == instance_id:
        cfg["active_instance_id"] = cfg["instances"][0]["id"]
    return True
