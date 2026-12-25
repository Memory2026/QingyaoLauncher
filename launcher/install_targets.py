"""r7.8 安装目标解析：把「在线资源 + 目标实例/版本」解析成真实落盘目录。

核心口径（与 GUI 解耦的纯逻辑层，便于 headless 测试）：

1. **实例 = 运行目录**：每个实例有自己的 ``game_dir``（mods/resourcepacks/shaderpacks/
   saves/config/skins 都在里面），启动时 ``--gameDir`` 指向它，所以模组一定能被游戏读到。
2. **版本 = 定义层**：``<install_root>/versions/<版本>/<版本>.json``（含 jar/libraries 引用）
   只描述版本本身，不存放模组。r7.8 让「一个游戏版本」自动对应「一个独立实例目录」，
   于是同一实例内也不再出现「26.4.1 与 1.21.11 共用同一个 mods」。
3. **先选目标，再安装**：``validate_target`` 在未选目标、版本未安装、数据包未选存档时
   一律返回不可安装，调用方据此禁用按钮，绝不静默写进默认目录。
4. **同名不静默丢文件**：``plan_file_write`` 明确返回 覆盖 / 改名 / 拦截 三种计划。
"""
from __future__ import annotations

import os
import re

from . import config as cfg_mod
from . import localfiles

#: 资源类型 → 实例目录下的子目录（"" 表示直接落到实例根目录，目前只有整合包）。
RESOURCE_SUBDIRS: dict[str, str] = {
    "mods": "mods",
    "resourcepacks": "resourcepacks",
    "shaderpacks": "shaderpacks",
    "datapacks": "datapacks",  # 真实落点是 saves/<存档>/datapacks
    "saves": "saves",
    "skins": "skins",
    "modpacks": "",
}

#: 各类型的真实落点说明（界面与交付说明共用，避免两处口径不一致）。
RESOURCE_DIR_NOTES: dict[str, str] = {
    "mods": "mods/（模组 jar）",
    "resourcepacks": "resourcepacks/（资源包 zip）",
    "shaderpacks": "shaderpacks/（光影包 zip）",
    "datapacks": "saves/<存档>/datapacks/（数据包必须选择存档）",
    "saves": "saves/<世界名>/（地图/世界）",
    "skins": "skins/（皮肤 png）",
    "modpacks": "<实例目录>/（整合包创建或落到独立实例）",
}

#: 需要用户再选一个存档的数据包类型。
KINDS_NEED_SAVE = ("datapacks",)

CONFLICT_OVERWRITE = "overwrite"
CONFLICT_RENAME = "rename"
CONFLICT_ASK = "ask"

#: 与 instances._slug 保持完全一致的规则（点号会被替换成下划线），
#: 否则「预演目录」与「真实创建的实例目录」会不一致（26.4.1 vs 26_4_1）。
_SAFE_CHARS = re.compile(r"[^\w\u4e00-\u9fff-]+")


def version_slug(version_id: str) -> str:
    """把版本 ID 变成实例 id（规则与 ``instances._slug`` 一致，保证预演目录=真实目录）。

    例：``26.4.1`` → ``26_4_1``、``fabric-loader-0.20.1-26.4.1`` → 同名下划线形式。
    """
    raw = str(version_id or "").strip()
    slug = _SAFE_CHARS.sub("_", raw).strip("._-")
    return slug or "instance"


def instance_ids(cfg: dict) -> list[str]:
    return [str(i.get("id") or "") for i in (cfg.get("instances") or []) if isinstance(i, dict)]


def instance_versions(inst: dict) -> list[str]:
    """实例绑定的版本 ID 列表（兼容单个 version 字段）。"""
    value = inst.get("version") if isinstance(inst, dict) else ""
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    text = str(value or "").strip()
    return [text] if text else []


def bind_instance_version(cfg: dict, inst: dict, version_id: str, loader: str = "") -> dict:
    """把版本 ID/加载器写回实例配置（幂等），供后续「同版本复用同一实例」判断。"""
    version_id = str(version_id or "").strip()
    if not version_id:
        return inst
    bound = instance_versions(inst)
    if version_id not in bound:
        bound.append(version_id)
    if isinstance(inst.get("version"), (list, tuple)):
        inst["version"] = bound
    elif len(bound) > 1:
        inst["version"] = bound
    else:
        inst["version"] = version_id
    if loader:
        inst["loader"] = str(loader)
    return inst


def find_instance_for_version(cfg: dict, version_id: str) -> dict | None:
    """查找已经绑定该版本的实例；先按实例绑定字段，再按实例目录标记文件。"""
    version_id = str(version_id or "").strip()
    if not version_id:
        return None
    for inst in cfg.get("instances") or []:
        if not isinstance(inst, dict):
            continue
        if version_id in instance_versions(inst):
            return inst
    for inst in cfg.get("instances") or []:
        if not isinstance(inst, dict):
            continue
        meta = cfg_mod.read_instance_meta(cfg_mod.instance_game_dir(cfg, inst))
        if version_id in instance_versions(meta):
            return inst
    return None


def ensure_version_instance(cfg: dict, version_id: str, *, install_root: str = "",
                            loader: str = "", name: str = "",
                            create: bool = True, make_active: bool = False) -> dict:
    """为某个游戏版本找到/创建一个独立实例目录（r7.8 版本隔离的落地方式）。

    返回 ``{"instance", "game_dir", "created", "bound", "install_root"}``。
    create=False 时只做「已存在就返回、不存在就给出将要创建的目录」的预演，
    供安装向导在选择目标时即时显示路径。
    """
    from . import instances as inst_mod

    version_id = str(version_id or "").strip()
    root = os.path.abspath(install_root or cfg_mod.install_root(cfg))
    existing = find_instance_for_version(cfg, version_id)
    if existing is not None:
        bind_instance_version(cfg, existing, version_id, loader)
        return {"instance": existing, "game_dir": cfg_mod.instance_game_dir(cfg, existing),
                "created": False, "bound": True, "install_root": root}

    base_id = version_slug(version_id)
    planned_id = base_id
    counter = 2
    taken = set(instance_ids(cfg))
    while planned_id in taken:
        planned_id = f"{base_id}_{counter}"
        counter += 1
    planned_dir = os.path.join(cfg_mod.instance_base(cfg), planned_id)
    if not create:
        preview = {"id": planned_id, "name": name or version_id or planned_id,
                   "game_directory": "", "version": version_id, "loader": loader}
        return {"instance": preview, "game_dir": planned_dir, "created": True,
                "bound": False, "install_root": root, "preview": True}

    inst = inst_mod.create_instance(cfg, name or version_id or base_id)
    bind_instance_version(cfg, inst, version_id, loader)
    cfg_mod.ensure_instance_structure(cfg, inst, version=version_id, loader=loader)
    if make_active:
        inst_mod.set_active(cfg, inst["id"])
    return {"instance": inst, "game_dir": cfg_mod.instance_game_dir(cfg, inst),
            "created": True, "bound": False, "install_root": root}


def target_for_instance(cfg: dict, inst: dict) -> dict:
    """把实例配置转成安装目标（instance 级目标）。"""
    return {
        "kind": "instance",
        "instance_id": str(inst.get("id") or ""),
        "name": str(inst.get("name") or inst.get("id") or ""),
        "game_dir": cfg_mod.instance_game_dir(cfg, inst),
        "install_root": cfg_mod.install_root(cfg),
        "version": " / ".join(instance_versions(inst)),
        "loader": str(inst.get("loader") or inst.get("mod_loader") or ""),
        "label": f"实例 · {inst.get('name') or inst.get('id')}",
    }


def target_for_version(cfg: dict, version_entry: dict, *, create: bool = False,
                       loader: str = "") -> dict:
    """把版本条目（local_versions.scan_versions 的结果）转成安装目标。

    版本目标的运行目录来自「该版本绑定的独立实例」；不存在时给出将要创建的目录预览，
    create=True 时才真正创建实例与目录结构。
    """
    version_id = str(version_entry.get("name") or version_entry.get("version_id") or "").strip()
    entry_loader = str(loader or version_entry.get("loader") or "").strip()
    root = str(version_entry.get("source_path") or "").strip() or cfg_mod.install_root(cfg)
    info = ensure_version_instance(
        cfg, version_id, install_root=root, loader=entry_loader,
        name=str(version_entry.get("title") or version_id), create=create)
    inst = info["instance"]
    return {
        "kind": "version",
        "version_id": version_id,
        "instance_id": str(inst.get("id") or ""),
        "name": str(version_entry.get("title") or version_id),
        "game_dir": info["game_dir"],
        "install_root": os.path.abspath(root),
        "version": version_id,
        "game_version": str(version_entry.get("game_version") or version_id),
        "loader": str(version_entry.get("loader") or entry_loader),
        "label": f"版本 · {version_entry.get('title') or version_id}"
                 f"（独立实例 {inst.get('id')}）",
        "new_instance": bool(info.get("created")),
    }


def resolve_dir(target: dict | None, kind: str, save_name: str = "",
                world_name: str = "") -> str:
    """计算真实落盘目录；目标为空时返回空串（调用方必须提示「请先选择」）。"""
    if not target:
        return ""
    game_dir = str(target.get("game_dir") or "")
    if not game_dir:
        return ""
    sub = RESOURCE_SUBDIRS.get(kind, localfiles.MANAGED_DIRS.get(kind, kind))
    if kind == "datapacks":
        save = str(save_name or "").strip()
        if save:
            return os.path.join(game_dir, "saves", save, "datapacks")
        return os.path.join(game_dir, "saves", "", "datapacks")
    if kind == "saves":
        world = str(world_name or "").strip()
        return os.path.join(game_dir, "saves", world) if world else os.path.join(game_dir, "saves")
    if kind == "modpacks":
        return game_dir
    return os.path.join(game_dir, sub) if sub else game_dir


def list_save_names(target: dict | None) -> list[str]:
    """列出目标实例下可供选择的世界存档名（数据包落点依赖存档）。"""
    if not target:
        return []
    game_dir = str(target.get("game_dir") or "")
    if not game_dir:
        return []
    names = []
    for item in localfiles.list_saves(game_dir):
        name = str(item.get("name") or "").strip()
        if name:
            names.append(name)
    return names


def _writable_check(path: str) -> tuple[bool, str]:
    """检查目录是否可写：不存在则尝试创建一层，失败给出中文原因。"""
    if not path:
        return False, "落盘目录为空。"
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as exc:
        return False, f"无法创建目录：{exc}"
    probe = os.path.join(path, f".qingyao_write_{os.getpid()}.tmp")
    try:
        with open(probe, "wb") as handle:
            handle.write(b"ok")
        os.remove(probe)
    except OSError as exc:
        return False, f"目录不可写：{exc}"
    return True, ""


def validate_target(target: dict | None, kind: str, save_name: str = "",
                    *, check_writable: bool = False) -> tuple[bool, str]:
    """安装前校验。返回 (是否可安装, 中文原因)；未选目标时一并给出提示文案。"""
    if not target:
        return False, "请先选择目标游戏版本（或实例），再点击安装。"
    game_dir = str(target.get("game_dir") or "")
    if not game_dir:
        return False, "目标没有可用目录，请先在版本选择页添加游戏目录。"
    version_id = str(target.get("version_id") or "").strip()
    if target.get("kind") == "version" and version_id:
        root = str(target.get("install_root") or "")
        if root and not os.path.isfile(os.path.join(root, "versions", version_id,
                                                    f"{version_id}.json")):
            return False, (f"该版本（{version_id}）在 {root} 下未安装，"
                           f"请先下载安装版本，不会写入默认目录。")
    if kind in KINDS_NEED_SAVE and not str(save_name or "").strip():
        return False, "数据包必须选择目标存档：落点为 saves/<存档>/datapacks。"
    if kind in KINDS_NEED_SAVE:
        saves = list_save_names(target)
        if saves and str(save_name or "").strip() not in saves:
            return False, f"存档「{save_name}」不在 {game_dir}/saves 下，请重新选择。"
    if check_writable:
        ok, reason = _writable_check(resolve_dir(target, kind, save_name))
        if not ok:
            return False, reason
    return True, ""


def unique_name(target_dir: str, filename: str) -> str:
    """同名时生成 ``name_1.jar``、``name_2.jar`` …（不覆盖已有文件）。"""
    name = os.path.basename(str(filename or "").strip())
    if not name:
        return name
    if not os.path.exists(os.path.join(target_dir, name)):
        return name
    stem, ext = os.path.splitext(name)
    index = 1
    while True:
        candidate = f"{stem}_{index}{ext}"
        if not os.path.exists(os.path.join(target_dir, candidate)):
            return candidate
        index += 1
        if index > 9999:
            raise ValueError("同名文件过多，无法自动命名")


def plan_file_write(target_dir: str, filename: str,
                    on_conflict: str = CONFLICT_RENAME) -> dict:
    """给出写入计划：``{"action": "new"|"overwrite"|"rename"|"ask", "final_name", "path"}``。"""
    name = os.path.basename(str(filename or "").strip())
    existing = bool(name) and os.path.exists(os.path.join(str(target_dir or ""), name))
    if not existing:
        return {"action": "new", "final_name": name,
                "path": os.path.join(str(target_dir or ""), name)}
    if on_conflict == CONFLICT_OVERWRITE:
        return {"action": "overwrite", "final_name": name,
                "path": os.path.join(target_dir, name)}
    if on_conflict == CONFLICT_ASK:
        return {"action": "ask", "final_name": name,
                "path": os.path.join(target_dir, name)}
    final = unique_name(target_dir, name)
    return {"action": "rename", "final_name": final,
            "path": os.path.join(target_dir, final)}


def describe_target(target: dict | None, kind: str, save_name: str = "") -> str:
    """界面「安装目标」一行的文案：实例 | 版本 | 加载器 | 落盘目录。"""
    if not target:
        return "安装目标：未选择｜请先点条目选择目标游戏版本，再安装（不会默认写入任何目录）"
    loader = str(target.get("loader") or "").strip() or "原版"
    version = str(target.get("version") or target.get("game_version") or "").strip() or "未绑定"
    path = resolve_dir(target, kind, save_name) or "—"
    return (f"安装目标：{target.get('label') or target.get('name')}｜版本：{version}｜"
            f"加载器：{loader}｜落盘目录：{path}")


def path_table(target: dict | None) -> list[tuple[str, str]]:
    """各资源类型在**该目标**下的真实落盘路径表（界面/说明共用）。"""
    if not target:
        return [(kind, "（未选择目标）") for kind in RESOURCE_SUBDIRS]
    rows: list[tuple[str, str]] = []
    for kind in RESOURCE_SUBDIRS:
        if kind == "datapacks":
            saves = list_save_names(target)
            sample = saves[0] if saves else "<存档>"
            rows.append((kind, resolve_dir(target, kind, sample)))
        elif kind == "saves":
            rows.append((kind, resolve_dir(target, kind, "<世界名>")))
        else:
            rows.append((kind, resolve_dir(target, kind)))
    return rows


def isolation_layout(cfg: dict, inst: dict | None = None) -> dict:
    """目录结构图数据：install_root / instance_base / 当前实例运行目录 / 版本定义目录。"""
    inst = inst or cfg_mod.get_active_instance(cfg)
    run_dir = cfg_mod.instance_game_dir(cfg, inst)
    root = cfg_mod.install_root(cfg)
    versions = [
        v for v in instance_versions(inst)
    ]
    return {
        "install_root": root,
        "instance_base": cfg_mod.instance_base(cfg),
        "instance_id": str(inst.get("id") or ""),
        "instance_name": str(inst.get("name") or ""),
        "run_dir": run_dir,
        "version_defs": [os.path.join(root, "versions", v) for v in versions],
        "shared_with_root": os.path.abspath(root) == os.path.abspath(run_dir),
    }


def summarize(target: dict | None, kind: str, save_name: str = "") -> dict:
    """一次性返回界面需要的全部字段，避免多处重复计算口径。"""
    ok, reason = validate_target(target, kind, save_name)
    return {
        "can_install": ok,
        "reason": reason,
        "dir": resolve_dir(target, kind, save_name),
        "text": describe_target(target, kind, save_name),
        "saves": list_save_names(target),
    }
