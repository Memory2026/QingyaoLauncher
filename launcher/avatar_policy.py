# -*- coding: utf-8 -*-
"""账户头像来源决策：三类账户三条独立分支（不靠默认值兜底、不互相串）。

用户规则（r7.8 逐条确认）：

====================  ================================  ==================
账户类型               皮肤来源                           是否按名字猜
====================  ================================  ==================
在线/正版（有 textures）服务端返回的真实皮肤（可能就是默认皮肤）  否，原样渲染
在线/正版（无 textures）官方 9 角色，seed=uuid 稳定哈希          否
离线                    官方 9 角色，seed=离线名稳定哈希         否
====================  ================================  ==================

要点：
- 正版账户「没换过皮肤」时，服务端返回的就是官方初始皮肤（9 种之一），
  启动器必须**原样渲染**，与游戏内形象一致；
- 服务端没返回 SKIN 纹理时，按 uuid 从官方 9 种里稳定分配（复刻官方“按账户 ID 分配”），
  体型按 ``metadata.model``（slim→slim 版、classic/未知→wide 版）；
- 离线账户用离线名作 seed，与在线分支**共用同一个** ``pick_default_skin``；
- **不存在按名字判性别的启发式**（早期版本已删除）。

本模块不 import Tk，headless 可测。
"""
from __future__ import annotations

from . import config as cfg_mod
from . import official_skins

#: 分支标识
BRANCH_TEXTURE = "texture"            # 用服务端返回的真实皮肤
BRANCH_ONLINE_DEFAULT = "online_default"   # 在线但无 textures → 按 model 回退官方 steve/alex
BRANCH_OFFLINE_DEFAULT = "offline_default"  # 离线 → 9 角色 + 名字倾向 + 稳定种子

#: 服务端没给 textures 时的 model → 官方角色
MODEL_CHARACTER = {"classic": "steve", "slim": "alex"}


def normalize_model(model: str) -> str:
    """把 skin model 归一化为 ``classic`` / ``slim`` / ``""``（未知）。"""
    raw = str(model or "").strip().lower()
    if raw in ("slim", "alex", "thin", "细臂"):
        return "slim"
    if raw in ("classic", "wide", "steve", "default", "标准"):
        return "classic"
    return ""


def model_from_account(acc: dict | None, auth: dict | None = None) -> str:
    """从账户 / 认证配置里读 skin model（先账户，再对应认证源）。"""
    acc = acc or {}
    auth = auth or {}
    for key in ("model", "skin_model"):
        val = normalize_model(acc.get(key))
        if val:
            return val
    mode = str(acc.get("mode") or acc.get("auth_type") or "").lower()
    src = {}
    if mode in ("microsoft",):
        src = auth.get("microsoft") or {}
    elif mode in ("external", "yggdrasil"):
        src = auth.get("external") or {}
    for key in ("skin_model", "model"):
        val = normalize_model(src.get(key))
        if val:
            return val
    return ""


def character_for_model(model: str) -> str:
    """无 textures 时的官方回退角色：classic→steve、slim→alex、未知→steve。"""
    return MODEL_CHARACTER.get(normalize_model(model), "steve")


def decide(acc: dict | None, auth: dict | None = None, mode: str | None = None,
           skin_url: str = "") -> dict:
    """返回头像来源决策。

    结果字段：
    - ``branch``：``texture`` / ``online_default`` / ``offline_default``
    - ``auth_type``：``offline`` / ``yggdrasil`` / ``microsoft``
    - ``skin_url``：仅 texture 分支有值
    - ``character`` / ``body``：非 texture 分支要画的官方角色
    - ``model``、``guessed_by_name``（只有离线为 True）、``reason``（中文说明）
    """
    acc = acc or {}
    auth = auth or {}
    auth_type = cfg_mod.account_auth_type(acc, mode or "")
    model = model_from_account(acc, auth)

    if auth_type == cfg_mod.AUTH_TYPE_OFFLINE:
        # 离线：seed = 离线账户名，走与「在线无 textures」**同一个**函数 pick_default_skin，
        # 不按名字判性别（r7.8 定稿：三条分支同一套逻辑，只是 seed 来源不同）。
        name = str(acc.get("name") or "")
        picked = official_skins.pick_default_skin(name, model)
        return {
            "branch": BRANCH_OFFLINE_DEFAULT,
            "auth_type": auth_type,
            "skin_url": "",
            "character": picked["character"],
            "body": picked["body"],
            "model": model,
            "seed_key": picked["seed_key"],
            "seed_source": "name",
            "reason": (f"离线账户 · 用官方初始皮肤（按账户名哈希稳定分配为 "
                       f"{picked['character'].title()}）"),
        }

    url = str(skin_url or acc.get("skin_url") or "").strip()
    if not url and auth_type == cfg_mod.AUTH_TYPE_MICROSOFT:
        url = str((auth.get("microsoft") or {}).get("skin_url") or "").strip()
    if not url and auth_type == cfg_mod.AUTH_TYPE_YGGDRASIL:
        url = str((auth.get("external") or {}).get("skin_url") or "").strip()
    if url:
        return {
            "branch": BRANCH_TEXTURE,
            "auth_type": auth_type,
            "skin_url": url,
            "character": "",
            "body": "slim" if model == "slim" else "wide",
            "model": model,
            "guessed_by_name": False,
            "reason": "服务端返回的真实皮肤（原样渲染，与游戏内一致）",
        }

    # 在线但服务端没给皮肤纹理：复刻官方规则——按账户 ID 从 9 个默认皮肤里稳定分配，
    # 与离线分支共用同一个 pick_default_skin，只是 seed 换成 uuid。
    uuid = str(acc.get("uuid") or acc.get("profile_uuid") or "").strip()
    name = str(acc.get("name") or "")
    picked = official_skins.pick_default_skin(uuid or name, model)
    seed_source = "uuid" if uuid else "name"
    source_note = ("按账户 UUID 稳定哈希" if uuid else "缺 UUID，按账户名稳定哈希近似")
    return {
        "branch": BRANCH_ONLINE_DEFAULT,
        "auth_type": auth_type,
        "skin_url": "",
        "character": picked["character"],
        "body": picked["body"],
        "model": model,
        "seed_key": picked["seed_key"],
        "seed_source": seed_source,
        "reason": (f"服务端未返回皮肤纹理 · {source_note}从官方 9 种默认皮肤分配为 "
                   f"{picked['character'].title()}（{picked['body']} 版）"),
    }
