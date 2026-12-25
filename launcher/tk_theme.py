# -*- coding: utf-8 -*-
"""Tk 回退版四套视觉方案（明亮黑白 / 晴空蓝 / 青草绿 / 薰衣紫）。

色值与文案和 Qt 侧 ``launcher/ui_qt/theme.py`` 保持同一套口径，
但本模块**不导入 PySide6**，供 Tk 界面在启动时与外观页切换时使用。

2026-12-22 用户口径：
* 只保留一个黑白方案 ``bright``（白底 + 近黑强调色），它是唯一的中性/黑白方案；
* 原 ``mist``（淡灰）/``dark``（深色）在用户屏幕上灰底接近黑色、容易混淆，
  不再作为独立方案，旧 key 读取时统一归位 ``bright``；
* 其余三个位置改为有明显区分度的彩色主题（蓝 / 绿 / 紫），仍遵守
  “配色只有两色：一个底色 + 一个强调色”的原则，表面底色保持白/浅底，
  只让强调色（按钮、选中态、导航、焦点描边等）变色。

配置位置：``config.json`` 的 ``appearance.theme``（与 Qt 侧同源）。
旧值 / 非法值 / 缺省一律归位 ``bright``（明亮默认）；旧 ``blue``（灰蓝）
升级为新的明确晴空蓝。
"""
from __future__ import annotations

DEFAULT_THEME = "bright"
THEME_ORDER = ("bright", "blue", "green", "violet")

THEME_LABELS = {
    "bright": "明亮（默认）",
    "blue": "晴空蓝",
    "green": "青草绿",
    "violet": "薰衣紫",
}

THEME_DESCRIPTIONS = {
    "bright": "白底 + 近黑强调色，唯一的黑白方案；默认。",
    "blue": "白底 + 明确晴空蓝强调色，按钮、选中态、导航与卡片全局生效。",
    "green": "白底 + 明确青草绿强调色（区别于旧深竹绿），全局生效。",
    "violet": "白底 + 明确薰衣紫强调色，全局生效。",
}

#: 方案卡片上的两个实色色块：(底色块, 强调色块)
THEME_SWATCHES = {
    "bright": ("#FFFFFF", "#2B2F33"),
    "blue": ("#FFFFFF", "#2563EB"),
    "green": ("#FFFFFF", "#15803D"),
    "violet": ("#FFFFFF", "#7C3AED"),
}

#: 每套方案对应 Tk ``gui.PALETTE`` 的键（同名键原地更新，样式函数即时读到新值）。
#: 彩色方案的表面色（rice/card/ink/line/text/muted）仍保持白/中性灰，
#: 只让 bamboo 系强调色与 pale/ink_2 浅底染色，避免整窗花掉。
THEMES = {
    "bright": {
        "rice": "#FFFFFF", "card": "#FFFFFF", "pale": "#F5F6F7",
        "ink": "#FFFFFF", "ink_2": "#F5F6F7", "ink_3": "#E4E4E4",
        "line": "#E6E6E6", "text": "#1B1B1B", "muted": "#6B7280",
        "warn": "#3D3D3D", "danger": "#3D3D3D",
        "bamboo": "#2B2F33", "bamboo_d": "#1F2226", "bamboo_l": "#D2D2D2",
        "on_accent": "#FFFFFF",
    },
    "blue": {
        "rice": "#FFFFFF", "card": "#FFFFFF", "pale": "#EAF1FE",
        "ink": "#FFFFFF", "ink_2": "#F3F7FE", "ink_3": "#DCE7FB",
        "line": "#E6E6E6", "text": "#1B1B1B", "muted": "#6B7280",
        "warn": "#3D3D3D", "danger": "#3D3D3D",
        "bamboo": "#2563EB", "bamboo_d": "#1D4ED8", "bamboo_l": "#BFDBFE",
        "on_accent": "#FFFFFF",
    },
    "green": {
        "rice": "#FFFFFF", "card": "#FFFFFF", "pale": "#EFFAF2",
        "ink": "#FFFFFF", "ink_2": "#F2FAF4", "ink_3": "#DDF2E3",
        "line": "#E6E6E6", "text": "#1B1B1B", "muted": "#6B7280",
        "warn": "#3D3D3D", "danger": "#3D3D3D",
        "bamboo": "#15803D", "bamboo_d": "#166534", "bamboo_l": "#BBF7D0",
        "on_accent": "#FFFFFF",
    },
    "violet": {
        "rice": "#FFFFFF", "card": "#FFFFFF", "pale": "#F4F1FE",
        "ink": "#FFFFFF", "ink_2": "#F6F4FE", "ink_3": "#E9E3FD",
        "line": "#E6E6E6", "text": "#1B1B1B", "muted": "#6B7280",
        "warn": "#3D3D3D", "danger": "#3D3D3D",
        "bamboo": "#7C3AED", "bamboo_d": "#6D28D9", "bamboo_l": "#DDD6FE",
        "on_accent": "#FFFFFF",
    },
}

#: 旧版主题 key / 中文名 → 新方案。
#: * mist/dark（淡灰/深色）在屏幕上容易被看成黑色，统一归位唯一黑白 bright；
#: * 旧 blue（低饱和灰蓝）升级为新的明确晴空蓝 blue；
#: * 其余历史彩色/竹绿等一律归位 bright。
LEGACY_ALIASES = {
    "mist": "bright",
    "dark": "bright",
    "blue": "blue",
    "淡灰": "bright",
    "深色": "bright",
    "灰蓝": "blue",
    "深色（默认）": "bright",
    "浅色": "bright",
    "墨蓝草绿（默认）": "bright",
    "竹绿（默认）": "bright",
    "竹青": "bright",
    "bamboo": "bright",
    "green": "bright",
}


def normalize(name) -> str:
    """非法/空值归位默认明亮；旧 key 按 :data:`LEGACY_ALIASES` 映射。"""
    key = str(name or "").strip().lower()
    if key in THEMES:
        return key
    mapped = LEGACY_ALIASES.get(key)
    if mapped in THEMES:
        return mapped
    return DEFAULT_THEME


def palette(name=None) -> dict:
    return dict(THEMES[normalize(name)])


def apply_to_palette(palette_dict: dict, name=None) -> str:
    """把方案色值原地写进 ``gui.PALETTE``（保持同一 dict 引用），返回实际生效键。"""
    key = normalize(name)
    palette_dict.update(THEMES[key])
    return key


def read_theme(cfg: dict | None) -> str:
    try:
        return normalize((cfg or {}).get("appearance", {}).get("theme"))
    except Exception:  # noqa: BLE001
        return DEFAULT_THEME


def write_theme(cfg: dict, key: str) -> str:
    key = normalize(key)
    cfg.setdefault("appearance", {})["theme"] = key
    return key
