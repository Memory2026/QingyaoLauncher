"""加载器选择弹窗的统一图标映射。

设计边界：
- 原版（无加载器）不使用草方块；优先读取用户本机 Minecraft 资源中的泥土/石头贴图；
  本机没有贴图时，运行时从 Mojang 官方 client.jar 只取单张贴图并缓存到
  ``cache/official_icons``，仍失败才由 GUI 绘制泥土像素占位。
- Fabric / Forge / NeoForge / Quilt 只在运行时从各自公开 GitHub 组织头像地址下载并缓存，
  不把第三方品牌图标复制进交付 zip；网络失败时由 GUI 绘制品牌色首字母占位。
- 不读取 PCL / HMCL / Prism Launcher 的专有图标；不把 Mojang 贴图打进交付 zip。

来源与许可说明见包内 ``NOTICE_素材来源_UI18.md``。
"""
from __future__ import annotations

import os
from typing import Any

from . import mc_icons, official_assets, resource_browser

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOADER_ICON_CACHE_DIR = os.path.join(PROJECT_ROOT, "cache", "loader_icons")

# 顺序与安装弹窗保持一致：原版、Fabric、Forge、NeoForge、Quilt。
LOADER_ORDER: tuple[str, ...] = ("vanilla", "fabric", "forge", "neoforge", "quilt")

LOADER_ICON_SPECS: dict[str, dict[str, Any]] = {
    "vanilla": {
        "label": "原版（无加载器）",
        "kind": "minecraft_dirt",
        # 明确不使用 grass；优先泥土，其次石头/箱子等原版语义方块。
        "mc_candidates": ["dirt", "stone", "box"],
        # 本机没有贴图时，运行时从官方 client.jar 只取这几张贴图并缓存。
        "official_blocks": ["dirt", "stone"],
        "remote_url": "",
        "source_url": "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json",
        "license": (
            "Minecraft 贴图版权归 Mojang/Microsoft；本包不打包游戏素材，"
            "只在运行时读取本机资源或从官方 client.jar 取单张贴图缓存到本地。"
        ),
        "fallback": {"bg": "#8b5a2b", "fg": "#f3e2c8", "initial": "原"},
    },
    "fabric": {
        "label": "Fabric",
        "kind": "remote_image",
        "remote_url": "https://avatars.githubusercontent.com/u/21025855?v=4",
        "source_url": "https://github.com/FabricMC",
        "project_url": "https://fabricmc.net/",
        "license": "GitHub 组织公开头像；图标版权归 FabricMC。本包仅运行时缓存，不内置再分发。",
        "fallback": {"bg": "#e9f1f8", "fg": "#315a7a", "initial": "F"},
    },
    "forge": {
        "label": "Forge",
        "kind": "remote_image",
        "remote_url": "https://avatars.githubusercontent.com/u/1390178?v=4",
        "source_url": "https://github.com/MinecraftForge",
        "project_url": "https://files.minecraftforge.net/",
        "license": "GitHub 组织公开头像；图标版权归 MinecraftForge/Forge 项目。本包仅运行时缓存，不内置再分发。",
        "fallback": {"bg": "#f3c18a", "fg": "#6b3a12", "initial": "Fg"},
    },
    "neoforge": {
        "label": "NeoForge",
        "kind": "remote_image",
        "remote_url": "https://avatars.githubusercontent.com/u/138629134?v=4",
        "source_url": "https://github.com/neoforged",
        "project_url": "https://neoforged.net/",
        "license": "GitHub 组织公开头像；图标版权归 NeoForged 项目。本包仅运行时缓存，不内置再分发。",
        "fallback": {"bg": "#b9d8f2", "fg": "#174a73", "initial": "N"},
    },
    "quilt": {
        "label": "Quilt",
        "kind": "remote_image",
        "remote_url": "https://avatars.githubusercontent.com/u/78571508?v=4",
        "source_url": "https://github.com/QuiltMC",
        "project_url": "https://quiltmc.org/en/",
        "license": "GitHub 组织公开头像；图标版权归 QuiltMC 项目。本包仅运行时缓存，不内置再分发。",
        "fallback": {"bg": "#d8ccff", "fg": "#432a86", "initial": "Q"},
    },
}

# 兼容旧调用/版本设置页可能传入的别名。
LOADER_ALIASES = {
    "none": "vanilla",
    "": "vanilla",
    "grass": "vanilla",
    "dirt": "vanilla",
}


def normalize_loader_id(loader_id: str | None) -> str:
    """把空值、旧别名和大小写统一为 LOADER_ORDER 中的键。"""
    key = str(loader_id or "").strip().lower()
    key = LOADER_ALIASES.get(key, key)
    return key if key in LOADER_ICON_SPECS else "vanilla"


def icon_spec(loader_id: str | None) -> dict[str, Any]:
    """返回加载器图标规格；未知键回退到原版规格。"""
    return LOADER_ICON_SPECS[normalize_loader_id(loader_id)]


def cache_dir() -> str:
    return LOADER_ICON_CACHE_DIR


def cached_icon_path(loader_id: str | None, cache_directory: str | None = None) -> str:
    """返回远程加载器图标的本地缓存路径；原版无远程 URL 时返回空字符串。"""
    spec = icon_spec(loader_id)
    url = str(spec.get("remote_url") or "")
    if not url:
        return ""
    return resource_browser.icon_cache_path(url, cache_directory or LOADER_ICON_CACHE_DIR)


def ensure_loader_icon(loader_id: str | None, timeout: int = 15, cache_directory: str | None = None) -> str:
    """按需下载并校验远程加载器图标，返回缓存文件路径。

    原版使用本机 Minecraft 资源或官方贴图缓存（见 :func:`ensure_vanilla_icon`），
    不调用远程品牌图标下载；网络失败时由 GUI 保留泥土像素占位。
    """
    key = normalize_loader_id(loader_id)
    spec = icon_spec(key)
    url = str(spec.get("remote_url") or "")
    if not url:
        raise ValueError("原版加载器图标使用本机 Minecraft 资源/官方贴图缓存，无远程品牌图标")
    return resource_browser.download_icon(url, cache_directory or LOADER_ICON_CACHE_DIR, timeout)


def official_block_candidates(loader_id: str | None = "vanilla") -> list[str]:
    """返回该加载器可用的官方方块贴图名（原版为 dirt/stone，其它为空）。"""
    spec = icon_spec(loader_id)
    return [str(name) for name in (spec.get("official_blocks") or [])]


def cached_official_block(loader_id: str | None = "vanilla", cache_directory: str | None = None) -> str:
    """返回已缓存的官方方块贴图路径；无缓存返回空字符串。"""
    for name in official_block_candidates(loader_id):
        path = official_assets.cached_block_texture(name, cache_directory)
        if path:
            return path
    return ""


def ensure_vanilla_icon(cache_directory: str | None = None, timeout: int = 45) -> str:
    """本机没有贴图时，从官方 client.jar 取单张泥土/石头贴图并缓存。

    失败时抛异常，由 GUI 保留泥土像素占位；同一进程内失败过不会重复联网。
    """
    names = official_block_candidates("vanilla") or ["dirt"]
    return official_assets.ensure_block_texture_cached(tuple(names), cache_directory, timeout)


def vanilla_icon_source(game_dir: str = "", cache_directory: str | None = None) -> str:
    """返回原版图标当前实际来源，供自检排查。

    - ``local``：当前游戏目录内找到 Mojang 贴图；
    - ``official_cache``：使用运行时下载的官方贴图缓存；
    - ``placeholder``：两者都没有，界面显示泥土像素占位。
    """
    for icon_name in icon_spec("vanilla").get("mc_candidates") or ["dirt"]:
        ref = mc_icons.find_version_texture_ref(game_dir or "", f"minecraft/textures/block/{icon_name}.png")
        if ref:
            return "local"
    if cached_official_block("vanilla", cache_directory):
        return "official_cache"
    return "placeholder"


def vanilla_icon_source_label(game_dir: str = "", cache_directory: str | None = None) -> str:
    """把来源枚举转成中文说明，供自检直接打印。"""
    source = vanilla_icon_source(game_dir, cache_directory)
    return {
        "local": "本机游戏目录贴图",
        "official_cache": "官方贴图运行时缓存（cache/official_icons）",
        "placeholder": "泥土像素占位（首次联网后自动下载官方贴图）",
    }.get(source, source)


def loader_icon_photo(loader_id: str | None, size: int = 34, game_dir: str = ""):
    """返回可直接放入 tk.Canvas 的 PhotoImage；无可用图片时返回 None。"""
    key = normalize_loader_id(loader_id)
    spec = icon_spec(key)
    size = max(8, int(size))

    if spec.get("kind") == "minecraft_dirt":
        for icon_name in spec.get("mc_candidates") or ["dirt"]:
            photo = mc_icons.icon_photo(game_dir or "", str(icon_name), size)
            if photo is not None:
                return photo
        # 本机没有贴图时使用运行时官方缓存，避免“永远只有占位”。
        cached = cached_official_block(key)
        if cached:
            return mc_icons.load_photo(cached, size, f"loader_{key}")
        return None

    path = cached_icon_path(key)
    if path and os.path.isfile(path) and os.path.getsize(path) > 0:
        return mc_icons.load_photo(path, size, f"loader_{key}")
    return None


def fallback_style(loader_id: str | None) -> dict[str, str]:
    """返回网络/本机资源缺失时的清晰占位配色与首字母。"""
    spec = icon_spec(loader_id)
    fallback = spec.get("fallback") or {}
    return {
        "bg": str(fallback.get("bg") or "#dfe7ee"),
        "fg": str(fallback.get("fg") or "#263746"),
        "initial": str(fallback.get("initial") or "?"),
    }
