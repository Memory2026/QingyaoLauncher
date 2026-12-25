"""运行时从用户本机 Minecraft 资源目录读取界面图标。

边界：
- 不把 Mojang 官方素材复制进源码或交付 zip；本模块只读取用户本机已安装游戏目录。
- 找不到资源、Pillow 不可用或图片损坏时返回 None，由 GUI 使用自研图标兜底。
- 不读取第三方启动器目录中的专有图标。
"""
from __future__ import annotations

import glob
import json
import os
import zipfile
from functools import lru_cache
from typing import Any

# 逻辑图标名 -> Minecraft 资源内相对路径候选（不带 assets/ 前缀）。
ICON_CANDIDATES: dict[str, list[str]] = {
    "grass": [
        "minecraft/textures/block/grass_block_top.png",
        "minecraft/textures/block/grass_block_side.png",
    ],
    "dirt": ["minecraft/textures/block/dirt.png"],
    "box": [
        "minecraft/textures/block/chest_front.png",
        "minecraft/textures/block/chest_top.png",
        "minecraft/textures/block/chest.png",
    ],
    "folder": [
        "minecraft/textures/block/oak_planks.png",
        "minecraft/textures/block/barrel_top.png",
    ],
    "image": [
        "minecraft/textures/item/painting.png",
        "minecraft/textures/block/oak_planks.png",
    ],
    "sun": [
        "minecraft/textures/block/sunflower_front.png",
        "minecraft/textures/item/sunflower.png",
    ],
    "map": [
        "minecraft/textures/item/map.png",
        "minecraft/textures/item/filled_map.png",
    ],
    "person": [
        "minecraft/textures/entity/player/wide/steve.png",
        "minecraft/textures/entity/player/steve.png",
        "minecraft/textures/entity/player/alex.png",
    ],
    "stop": ["minecraft/textures/block/redstone_block.png"],
    "play": [
        "minecraft/textures/item/arrow.png",
        "minecraft/textures/block/grass_block_top.png",
    ],
    "gear": [
        "minecraft/textures/item/nether_star.png",
        "minecraft/textures/block/crafting_table_top.png",
    ],
    "mods": [
        "minecraft/textures/block/crafting_table_front.png",
        "minecraft/textures/item/nether_star.png",
    ],
    "datapacks": ["minecraft/textures/item/book.png"],
    "resourcepacks": ["minecraft/textures/item/painting.png"],
    "shaderpacks": ["minecraft/textures/block/sunflower_front.png"],
    "saves": ["minecraft/textures/item/map.png"],
    "skins": ["minecraft/textures/entity/player/wide/steve.png"],
    "import": ["minecraft/textures/item/chest.png", "minecraft/textures/block/chest_front.png"],
    "export": ["minecraft/textures/item/chest.png", "minecraft/textures/block/chest_front.png"],
    "search": [
        "minecraft/textures/item/Spyglass.png",
        "minecraft/textures/item/glass_pane.png",
        "minecraft/textures/block/glass.png",
    ],
    "refresh": [
        "minecraft/textures/item/clock.png",
        "minecraft/textures/block/repeater.png",
    ],
    "download": [
        "minecraft/textures/item/arrow.png",
        "minecraft/textures/block/hopper.png",
    ],
    "close": [
        "minecraft/textures/block/barrier.png",
        "minecraft/textures/item/barrier.png",
    ],
    "copy": ["minecraft/textures/item/paper.png", "minecraft/textures/item/book.png"],
    "save": ["minecraft/textures/item/book.png", "minecraft/textures/block/bookshelf.png"],
    "trash": ["minecraft/textures/block/lava_bucket.png", "minecraft/textures/item/lava_bucket.png"],
    "key": ["minecraft/textures/item/key.png", "minecraft/textures/item/iron_ingot.png"],
    "globe": ["minecraft/textures/item/map.png", "minecraft/textures/block/grass_block_top.png"],
    "external": ["minecraft/textures/item/ender_pearl.png", "minecraft/textures/block/ender_chest_front.png"],
    "account": ["minecraft/textures/entity/player/wide/steve.png", "minecraft/textures/entity/player/steve.png"],
}

# 版本分组 -> 本机 Minecraft 资源中的候选方块/物品贴图。
# 只列候选路径；不同版本资源布局可能变化，运行时逐个探测，缺失则返回 None。
VERSION_GROUP_CANDIDATES: dict[str, list[str]] = {
    "release": [
        "minecraft/textures/block/grass_block_top.png",
        "minecraft/textures/block/grass_block_side.png",
        "minecraft/textures/block/dirt.png",
    ],
    "snapshot": [
        "minecraft/textures/block/command_block_front.png",
        "minecraft/textures/block/command_block_side.png",
        "minecraft/textures/block/command_block_back.png",
        "minecraft/textures/block/jigsaw_top.png",
        "minecraft/textures/block/jigsaw_side.png",
        "minecraft/textures/block/crafting_table_top.png",
        "minecraft/textures/block/crafting_table_front.png",
    ],
    "old": [
        "minecraft/textures/block/cobblestone.png",
        "minecraft/textures/block/stone.png",
        "minecraft/textures/block/dirt.png",
    ],
    "april_fools": [
        "minecraft/textures/block/gold_block.png",
        "minecraft/textures/block/yellow_wool.png",
        "minecraft/textures/block/gold_ingot.png",
    ],
    "other": [
        "minecraft/textures/block/chest_front.png",
        "minecraft/textures/block/oak_planks.png",
    ],
}

# 人物皮肤只取头部区域，避免整张 64x64 皮肤缩成小图标后看不清。
CROP_FRACTION: dict[str, tuple[float, float, float, float]] = {
    "person": (0.125, 0.125, 0.25, 0.25),
    "skins": (0.125, 0.125, 0.25, 0.25),
}


def _normalize_rel(relative_path: str) -> str:
    rel = relative_path.replace("\\", "/").lstrip("/")
    if not rel.startswith("assets/"):
        rel = "assets/" + rel
    return rel


def find_asset_path(game_dir: str, relative_path: str) -> str | None:
    """在 game_dir/assets 下按直接路径或 index hash 定位真实贴图文件。"""
    if not game_dir or not os.path.isdir(game_dir):
        return None
    rel = _normalize_rel(relative_path)
    direct = os.path.join(game_dir, rel)
    if os.path.isfile(direct):
        return direct

    index_dir = os.path.join(game_dir, "assets", "indexes")
    if not os.path.isdir(index_dir):
        return None
    index_files = sorted(glob.glob(os.path.join(index_dir, "*.json")), reverse=True)
    for index_path in index_files:
        try:
            with open(index_path, "r", encoding="utf-8") as f:
                data: dict[str, Any] = json.load(f)
            objects = data.get("objects") or {}
            obj = objects.get(rel.removeprefix("assets/"))
            if not isinstance(obj, dict):
                continue
            digest = str(obj.get("hash") or "")
            if not digest:
                continue
            object_path = os.path.join(game_dir, "assets", "objects", digest[:2], digest)
            if os.path.isfile(object_path):
                return object_path
        except Exception:
            continue
    return None


@lru_cache(maxsize=128)
def load_photo(path: str, size: int, crop_key: str = ""):
    """用 Pillow 缩放为正方形 PhotoImage；失败返回 None。"""
    try:
        from PIL import Image, ImageTk
    except Exception:
        return None
    try:
        if "::" in path:
            jar_path, entry = path.split("::", 1)
            with zipfile.ZipFile(jar_path) as zf:
                with zf.open(entry) as fh:
                    img = Image.open(fh)
                    img.load()
        else:
            img = Image.open(path)
        img = img.convert("RGBA")
        if crop_key and crop_key in CROP_FRACTION:
            left, top, right, bottom = CROP_FRACTION[crop_key]
            w, h = img.size
            img = img.crop((int(w * left), int(h * top), int(w * right), int(h * bottom)))
        # 居中正方形裁剪，避免非方形贴图拉伸。
        w, h = img.size
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 2
        img = img.crop((left, top, left + side, top + side))
        img = img.resize((max(8, int(size)), max(8, int(size))), Image.LANCZOS)
        return ImageTk.PhotoImage(img)
    except Exception:
        return None


def icon_photo(game_dir: str, icon_name: str, size: int = 24):
    """返回本机官方贴图 PhotoImage；无可用资源时返回 None。"""
    candidates = ICON_CANDIDATES.get(icon_name, [])
    for rel in candidates:
        ref = find_version_texture_ref(game_dir, rel)
        if not ref:
            continue
        photo = load_photo(ref, int(size), icon_name)
        if photo is not None:
            return photo
    return None


def find_jar_texture_ref(game_dir: str, relative_path: str) -> str | None:
    """在已安装版本 jar 中查找贴图，返回 ``jar路径::条目名``；不解压游戏文件。"""
    if not game_dir or not os.path.isdir(game_dir):
        return None
    versions_dir = os.path.join(game_dir, "versions")
    if not os.path.isdir(versions_dir):
        return None
    jars: list[str] = []
    for pattern in (os.path.join(versions_dir, "*", "*.jar"), os.path.join(versions_dir, "*.jar")):
        jars.extend(glob.glob(pattern))
    # 优先最近修改的版本 jar；找不到时仍继续扫描其它版本。
    jars = sorted(set(jars), key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0, reverse=True)
    for jar in jars:
        try:
            with zipfile.ZipFile(jar) as zf:
                if relative_path in zf.namelist():
                    return f"{jar}::{relative_path}"
        except (OSError, zipfile.BadZipFile):
            continue
    return None


def find_version_texture_ref(game_dir: str, relative_path: str) -> str | None:
    """先查 assets 目录/索引，再查版本 jar；返回可被 load_photo 读取的引用。"""
    direct = find_asset_path(game_dir, relative_path)
    if direct:
        return direct
    return find_jar_texture_ref(game_dir, relative_path)


def version_icon_photo(game_dir: str, group: str, size: int = 32):
    """按版本分组返回本机官方方块图标；本机没有对应贴图时返回 None。"""
    group = group or "release"
    candidates = VERSION_GROUP_CANDIDATES.get(group, VERSION_GROUP_CANDIDATES["other"])
    for rel in candidates:
        ref = find_version_texture_ref(game_dir, rel)
        if not ref:
            continue
        photo = load_photo(ref, int(size), f"version_{group}")
        if photo is not None:
            return photo
    return None


def official_icon_cache_dir() -> str:
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(project_root, "cache", "official_icons")


def _download_to_file(url: str, target: str, timeout: int = 30) -> str:
    import requests

    os.makedirs(os.path.dirname(target), exist_ok=True)
    resp = requests.get(url, timeout=timeout, headers={"User-Agent": "mc-offline-launcher/1.0"})
    resp.raise_for_status()
    tmp = target + ".part"
    with open(tmp, "wb") as f:
        f.write(resp.content)
    os.replace(tmp, target)
    return target


def download_official_version_icon(version_id: str, cache_dir: str | None = None) -> str:
    """从官方版本清单/资产索引下载指定版本的启动器图标到本地缓存。

    这是运行时按需下载，不把 Mojang 素材打包进 zip；用户本机已有游戏资源时优先走本机读取。
    """
    import requests

    cache_dir = cache_dir or official_icon_cache_dir()
    manifest_url = "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json"
    manifest = requests.get(
        manifest_url, timeout=25, headers={"User-Agent": "mc-offline-launcher/1.0"}
    ).json()
    entry = next((v for v in manifest.get("versions", []) if v.get("id") == version_id), None)
    if entry is None:
        raise FileNotFoundError(f"官方清单中找不到版本：{version_id}")
    version_json = requests.get(
        entry["url"], timeout=25, headers={"User-Agent": "mc-offline-launcher/1.0"}
    ).json()
    asset_index_url = (version_json.get("assetIndex") or {}).get("url")
    if not asset_index_url:
        raise ValueError(f"版本 {version_id} 没有资产索引")
    index = requests.get(
        asset_index_url, timeout=25, headers={"User-Agent": "mc-offline-launcher/1.0"}
    ).json()
    obj = (index.get("objects") or {}).get("icons/icon_128x128.png")
    if not obj or not obj.get("hash"):
        raise FileNotFoundError(f"版本 {version_id} 的资产索引缺少官方图标")
    digest = obj["hash"]
    url = f"https://resources.download.minecraft.net/{digest[:2]}/{digest}"
    target = os.path.join(cache_dir, f"{version_id}_{digest}.png")
    if os.path.isfile(target) and os.path.getsize(target) > 0:
        return target
    return _download_to_file(url, target)


def ensure_official_group_icon(group: str, cache_dir: str | None = None) -> str:
    """按分组选择一个官方版本图标并缓存；用于本机缺失时的一键联网加载。"""
    import requests

    manifest = requests.get(
        "https://launchermeta.mojang.com/mc/game/version_manifest_v2.json",
        timeout=25,
        headers={"User-Agent": "mc-offline-launcher/1.0"},
    ).json()
    latest = manifest.get("latest") or {}
    versions = manifest.get("versions") or []
    if group == "snapshot":
        version_id = latest.get("snapshot")
    elif group == "old":
        version_id = next(
            (v.get("id") for v in versions if v.get("type") in {"old_beta", "old_alpha", "old"}),
            None,
        )
    elif group == "april_fools":
        from . import versions as version_mod

        version_id = next(
            (v.get("id") for v in versions if version_mod.is_april_fools_version(v)),
            None,
        )
    else:
        version_id = latest.get("release")
    if not version_id:
        raise FileNotFoundError(f"官方清单中没有可用的 {group} 图标版本")
    return download_official_version_icon(version_id, cache_dir)
