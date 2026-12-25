# -*- coding: utf-8 -*-
"""无皮肤账户的原版默认头像选择（Steve / Alex）。

选择规则（确定性、离线、可测试，不随机、不依赖网络）：

1. 名字显式性别词优先：
   - 含 ``alex / girl / female / woman / 女 / 她 / 姐 / 妹`` -> Alex；
   - 含 ``steve / boy / male / man / 男 / 他 / 哥 / 弟`` -> Steve。
2. 其余名字用 ``sha256(名字)`` 首字节奇偶稳定分配：同一名字永远得到同一结果，
   离线用户名改变后选择随之改变，不依赖网络、不使用随机数。
3. 空名字默认 Steve。

GUI 只负责按返回值取 ``assets/logo/steve_head.png`` / ``alex_head.png``；
本模块不 import Tk，自检与打包脚本可安全引用。
"""
from __future__ import annotations

import hashlib

from . import branding

STEVE = "steve"
ALEX = "alex"

FEMALE_TOKENS = ("alex", "girl", "female", "woman", "女", "她", "姐", "妹")
MALE_TOKENS = ("steve", "boy", "male", "man", "男", "他", "哥", "弟")


def normalize_name(name: str | None) -> str:
    return str(name or "").strip()


def choose_default_skin(name: str | None) -> str:
    """按角色名稳定返回 ``"steve"`` 或 ``"alex"``。"""
    n = normalize_name(name).lower()
    if not n:
        return STEVE
    if any(token in n for token in FEMALE_TOKENS):
        return ALEX
    if any(token in n for token in MALE_TOKENS):
        return STEVE
    digest = hashlib.sha256(n.encode("utf-8")).digest()
    return ALEX if (digest[0] & 1) else STEVE


def default_head_path(kind: str) -> str:
    """返回指定默认皮肤的脸部 PNG 绝对路径（资源缺失时由调用方兜底）。"""
    return branding.default_head_path(kind)
