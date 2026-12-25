# -*- coding: utf-8 -*-
"""账户默认头像：官方 9 角色皮肤 + 稳定哈希分配（唯一一套函数）。

素材来源
--------
官方客户端 ``client-26.4.1.jar`` 内
``assets/minecraft/textures/entity/player/{wide,slim}/*.png``。本项目把 9 个角色的
64×64 官方皮肤放进 ``assets/skins/official/``，运行时直接读包内文件，**不联网**。

分配规则（r7.8 定稿，三条分支共用同一个函数）
--------------------------------------------
======================  ==========================  ====================
情况                      seed 来源                    是否按名字猜
======================  ==========================  ====================
在线有 textures          不使用本函数（原样渲染皮肤）   否
在线无 textures          ``uuid``（无则账户名）         否
离线                     ``离线账户名``                否
======================  ==========================  ====================

:func:`pick_default_skin` 用 ``sha256(seed_key)`` 取模 9 选角色（**不用内置 hash()**，
它带进程随机盐、跨进程不稳定），体型由 ``model`` 决定：``slim`` → slim 版、
``classic``/未知 → wide 版。同一 seed 永远同一角色。

官方规则本身就是「未使用自定义皮肤时按账户 ID 从 9 种默认皮肤里分配」，所以在线账户
用 uuid 作 seed 与官方行为一致；离线账户没有真实 uuid，用离线名作 seed，保证同一离线名
每次启动头像不变。

说明：wide / slim 只影响 3D 身体的胳膊粗细，头部正面 ``(8,8)-(16,16)`` 两版完全一样，
所以 2D 头像用同一张贴图；``body`` 字段照样保留，供后续 3D 渲染使用。
"""
from __future__ import annotations

import hashlib
import os

#: 官方 9 个默认角色（与官方 jar 内 wide/slim 文件名一致）。
CHARACTERS = ("steve", "alex", "ari", "efe", "kai", "makena", "noor", "sunny", "zuri")

#: 官方 9 角色常量表：默认体型 + 加入版本（交付说明里直接引用这张表）。
CHARACTER_TABLE = {
    "steve":  {"body": "wide", "since": "2009"},
    "alex":   {"body": "slim", "since": "2014-08"},
    "ari":    {"body": "wide", "since": "2022-10"},
    "efe":    {"body": "slim", "since": "2022-10"},
    "kai":    {"body": "wide", "since": "2022-10"},
    "makena": {"body": "slim", "since": "2022-10"},
    "noor":   {"body": "wide", "since": "2022-10"},
    "sunny":  {"body": "slim", "since": "2022-10"},
    "zuri":   {"body": "slim", "since": "2022-10"},
}

#: 官方素材目录（相对项目根）。
SKIN_DIR_PARTS = ("assets", "skins", "official")


def _repo_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def skin_dir() -> str:
    return os.path.join(_repo_root(), *SKIN_DIR_PARTS)


def character_body(character: str) -> str:
    """返回该角色的**官方默认**体型：``slim`` 或 ``wide``。"""
    info = CHARACTER_TABLE.get(str(character or "").lower())
    return info["body"] if info else "wide"


def body_for_model(model: str) -> str:
    """按皮肤 ``model`` 决定体型：``slim`` → slim、``classic``/未知 → wide。"""
    return "slim" if str(model or "").strip().lower() == "slim" else "wide"


def texture_path(character: str, body: str = "") -> str:
    """官方 64×64 皮肤贴图路径；缺 slim 版时回退 wide（头部正面两版像素相同）。"""
    ch = str(character or "").lower()
    if ch not in CHARACTERS:
        ch = "steve"
    bd = str(body or character_body(ch)).lower()
    if bd not in ("wide", "slim"):
        bd = character_body(ch)
    for name in (f"{ch}_{bd}.png", f"{ch}_wide.png", f"{ch}.png"):
        path = os.path.join(skin_dir(), name)
        if os.path.isfile(path):
            return path
    return os.path.join(skin_dir(), f"{ch}_wide.png")


def head_path(character: str, body: str = "") -> str:
    """预生成好的 256px 头部 PNG（缺失时由调用方用 pixel_avatar 现场合成）。"""
    ch = str(character or "").lower()
    if ch not in CHARACTERS:
        ch = "steve"
    return os.path.join(skin_dir(), f"{ch}_head.png")


def available_characters() -> tuple:
    """仅返回**包内确实存在贴图**的角色（打包缺失时不会崩）。"""
    return tuple(ch for ch in CHARACTERS if os.path.isfile(texture_path(ch)))


def seed_value(seed_key: str) -> int:
    """稳定种子：``sha256(seed_key)`` 前 8 字节转整数（**不用内置 hash()**）。"""
    raw = str(seed_key or "").strip().lower() or "player"
    digest = hashlib.sha256(raw.encode("utf-8", "ignore")).digest()
    return int.from_bytes(digest[:8], "big")


def pick_default_skin(seed_key: str, model: str = "") -> dict:
    """**唯一**的默认头像分配函数：按 seed 从官方 9 角色里稳定选一个。

    - 在线无 textures：``seed_key = uuid``（没有 uuid 时用账户名）；
    - 离线账户：``seed_key = 离线账户名``；
    - ``model``：``slim`` → slim 版贴图，``classic``/未知 → wide 版；
    - 返回 ``{"character", "body", "seed_key", "seed", "index"}``，同一 seed 恒定。
    """
    key = str(seed_key or "").strip().lower() or "player"
    usable = list(available_characters()) or list(CHARACTERS)
    seed = seed_value(key)
    index = seed % len(usable)
    character = usable[index]
    return {"character": character, "body": body_for_model(model),
            "seed_key": key, "seed": seed, "index": index}


def pick_character_by_account(uuid: str = "", name: str = "", model: str = "") -> dict:
    """兼容包装：有 uuid 用 uuid 作 seed，否则用账户名（内部仍是 pick_default_skin）。"""
    key = str(uuid or "").strip() or str(name or "").strip()
    picked = pick_default_skin(key, model)
    picked["source"] = "uuid" if str(uuid or "").strip() else "name"
    return picked


def describe_choice(seed_key: str, model: str = "") -> str:
    """界面用中文说明（例如：``默认头像 Sunny（slim 版 · 按账户哈希稳定分配）``）。"""
    info = pick_default_skin(seed_key, model)
    return (f"默认头像 {info['character'].title()}"
            f"（{info['body']} 版 · 按账户哈希稳定分配）")


def allocation_table() -> list:
    """三段式对照表（写进交付说明）：情况 → seed 来源 → 是否按名字猜。"""
    return [
        ("在线/正版 · 有 textures", "不使用（原样渲染服务端皮肤）", "否"),
        ("在线/正版 · textures 缺失", "uuid（无则账户名）", "否"),
        ("离线账户", "离线账户名", "否"),
    ]
