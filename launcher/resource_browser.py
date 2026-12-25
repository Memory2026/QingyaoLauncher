"""UI18 资源中心浏览器纯逻辑层。

职责：
- 统一七个资源分类的真实数据源、目标目录、筛选选项；
- 构造 Modrinth /v2/search 参数（含 offset 分页与真实 category facet）；
- 格式化下载量、更新时间、兼容版本/加载器、标签；
- 远程项目图标 URL 的本地缓存路径与下载校验。

边界：
- 不内置任何第三方模组、整合包、光影或图标文件；
- CurseForge 下载需要 API Key，当前版本不伪造搜索结果；
- 地图（saves）复用同一在线卡片/分页框架，数据源为 world_sources 的内置精选索引
  与可插拔适配器（Modrinth 无独立世界类型，Planet Minecraft/CurseForge 暂未接入）；
- 皮肤（skins）暂无已接入的公开在线数据源，使用本地列表客户端分页。
"""
from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests

from . import modrinth

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICON_CACHE_DIR = os.path.join(PROJECT_ROOT, "cache", "resource_icons")

CATEGORY_ORDER = (
    "mods",
    "modpacks",
    "datapacks",
    "resourcepacks",
    "shaderpacks",
    "saves",
    "skins",
)

CATEGORY_LABELS = {
    "mods": "模组",
    "modpacks": "整合包",
    "datapacks": "数据包",
    "resourcepacks": "资源包",
    "shaderpacks": "光影包",
    "saves": "地图",
    "skins": "皮肤",
}

# 每个分类只声明当前代码真实接入的数据源与目标目录。
CATEGORY_META: dict[str, dict] = {
    "mods": {
        "label": "模组",
        "online": True,
        "project_type": "mod",
        "target_dir": "mods",
        "install_kind": "file",
        "loaders": ["fabric", "forge", "quilt", "neoforge"],
        "tags": [
            "adventure", "cursed", "decoration", "economy", "equipment", "food",
            "game-mechanics", "library", "magic", "management", "minigame", "mobs",
            "optimization", "social", "storage", "technology", "transportation",
            "utility", "worldgen",
        ],
    },
    "modpacks": {
        "label": "整合包",
        "online": True,
        "project_type": "modpack",
        "target_dir": None,
        "install_kind": "modpack",
        "loaders": ["fabric", "forge", "quilt", "neoforge"],
        "tags": [
            "adventure", "challenging", "combat", "kitchen-sink", "lightweight",
            "magic", "multiplayer", "optimization", "quests", "technology",
        ],
    },
    "datapacks": {
        "label": "数据包",
        "online": True,
        # Modrinth 实测 project_type:datapack 会被忽略并返回普通 mod；
        # 真实可用组合是 project_type:mod + categories:datapack。
        "project_type": "datapack",
        "target_dir": "datapacks",
        "install_kind": "file",
        "loaders": ["fabric", "forge", "quilt", "neoforge"],
        "tags": [
            "adventure", "decoration", "game-mechanics", "magic", "mobs",
            "technology", "utility", "worldgen",
        ],
    },
    "resourcepacks": {
        "label": "资源包",
        "online": True,
        "project_type": "resourcepack",
        "target_dir": "resourcepacks",
        "install_kind": "file",
        "loaders": [],
        "tags": [
            "128x", "16x", "256x", "32x", "48x", "512x+", "64x", "8x-", "audio",
            "blocks", "combat", "core-shaders", "cursed", "decoration", "entities",
            "environment", "equipment", "fonts", "gui", "items", "locale", "modded",
            "models", "realistic", "simplistic", "themed", "tweaks", "utility",
            "vanilla-like",
        ],
    },
    "shaderpacks": {
        "label": "光影包",
        "online": True,
        "project_type": "shader",
        "target_dir": "shaderpacks",
        "install_kind": "file",
        "loaders": ["iris", "optifine"],
        "tags": [
            "atmosphere", "bloom", "cartoon", "colored-lighting", "cursed",
            "fantasy", "foliage", "high", "low", "medium", "path-tracing", "pbr",
            "potato", "realistic", "reflections", "screenshot", "semi-realistic",
            "shadows", "vanilla-like",
        ],
    },
    "saves": {
        "label": "地图",
        # r4：地图页与模组页同构（在线卡片 + 筛选 + 分页），数据源走 world_sources。
        "online": True,
        "source": "worlds",
        "online_title": "在线地图 · 精选与公开来源",
        "type_label": "地图类型：",
        "project_type": None,
        "target_dir": "saves",
        "install_kind": "link",
        "loaders": [],
        "tags": [],
    },
    "skins": {
        "label": "皮肤",
        "online": False,
        "project_type": None,
        "target_dir": "skins",
        "install_kind": "local",
        "loaders": [],
        "tags": [],
    },
}

LOADER_LABELS = {
    "fabric": "Fabric",
    "forge": "Forge",
    "quilt": "Quilt",
    "neoforge": "NeoForge",
    "iris": "Iris",
    "optifine": "OptiFine",
    "liteloader": "LiteLoader",
}

TAG_LABELS = {
    "adventure": "冒险",
    "challenging": "硬核挑战",
    "combat": "战斗",
    "kitchen-sink": "大杂烩",
    "lightweight": "轻量",
    "magic": "魔法",
    "multiplayer": "多人",
    "optimization": "性能优化",
    "quests": "任务",
    "technology": "科技",
    "cursed": "趣味/魔改",
    "decoration": "装饰",
    "economy": "经济",
    "equipment": "装备",
    "food": "食物",
    "game-mechanics": "游戏机制",
    "library": "前置库",
    "management": "管理",
    "minigame": "小游戏",
    "mobs": "生物",
    "social": "社交",
    "storage": "存储",
    "transportation": "交通",
    "utility": "实用",
    "worldgen": "世界生成",
    "audio": "音频",
    "blocks": "方块",
    "core-shaders": "核心着色器",
    "entities": "实体",
    "environment": "环境",
    "fonts": "字体",
    "gui": "界面",
    "items": "物品",
    "locale": "语言",
    "modded": "模组风格",
    "models": "模型",
    "realistic": "写实",
    "simplistic": "简约",
    "themed": "主题",
    "tweaks": "微调",
    "vanilla-like": "原版风",
    "atmosphere": "氛围",
    "bloom": "辉光",
    "cartoon": "卡通",
    "colored-lighting": "彩色光照",
    "fantasy": "幻想",
    "foliage": "植被",
    "high": "高画质",
    "low": "低画质",
    "medium": "中画质",
    "path-tracing": "路径追踪",
    "pbr": "PBR 材质",
    "potato": "低配",
    "reflections": "反射",
    "screenshot": "截图友好",
    "semi-realistic": "半写实",
    "shadows": "阴影",
    "128x": "128x",
    "16x": "16x",
    "256x": "256x",
    "32x": "32x",
    "48x": "48x",
    "512x+": "512x+",
    "64x": "64x",
    "8x-": "8x-",
    "datapack": "数据包",
}

_MC_VERSION_RE = re.compile(r"^\d+(?:\.\d+){1,2}(?:-.*)?$")


def category_meta(category: str) -> dict:
    return CATEGORY_META.get(category, {})


def is_online_category(category: str) -> bool:
    return bool(CATEGORY_META.get(category, {}).get("online"))


def loader_options(category: str) -> list[tuple[str, str]]:
    meta = category_meta(category)
    return [("all", "全部加载器")] + [
        (key, LOADER_LABELS.get(key, key)) for key in meta.get("loaders", [])
    ]


def type_options(category: str) -> list[tuple[str, str]]:
    meta = category_meta(category)
    if meta.get("source") == "worlds":
        # 地图类型（生存/解谜/冒险/恐怖/跑酷等）由 world_sources 提供，与模组标签解耦。
        from . import world_sources

        return world_sources.genre_options()
    return [("all", "全部类型")] + [
        (key, TAG_LABELS.get(key, key)) for key in meta.get("tags", [])
    ]


def format_downloads(value: int | float | None) -> str:
    """中文单位下载量；原始数值仍保留在 hit['downloads'] 中用于排序/日志。"""
    try:
        n = float(value or 0)
    except (TypeError, ValueError):
        return "下载量未知"
    if n >= 100_000_000:
        return f"{n / 100_000_000:.2f} 亿次"
    if n >= 10_000:
        return f"{n / 10_000:.1f} 万次"
    return f"{int(n)} 次"


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def format_relative_time(value: str | None, now: datetime | None = None) -> str:
    dt = _parse_dt(value)
    if dt is None:
        return "时间未知"
    now = now or datetime.now(timezone.utc)
    delta = now - dt.astimezone(timezone.utc)
    seconds = max(0, int(delta.total_seconds()))
    if seconds < 60:
        return "刚刚"
    if seconds < 3600:
        return f"{seconds // 60} 分钟前"
    if seconds < 86400:
        return f"{seconds // 3600} 小时前"
    if seconds < 86400 * 30:
        return f"{seconds // 86400} 天前"
    if seconds < 86400 * 365:
        return f"{seconds // (86400 * 30)} 个月前"
    return format_date(value)


def format_date(value: str | None) -> str:
    dt = _parse_dt(value)
    if dt is None:
        return "时间未知"
    local = dt.astimezone()
    return local.strftime("%Y/%m/%d")


def compatibility_text(hit: dict, game_version: str | None = None) -> str:
    versions = [str(v) for v in (hit.get("versions") or []) if v]
    categories = [str(c).lower() for c in (hit.get("categories") or [])]
    loaders = [LOADER_LABELS.get(c, c) for c in categories if c in LOADER_LABELS]
    parts: list[str] = []
    if game_version:
        parts.append(f"MC {game_version}")
    elif versions:
        if hit.get("latest_version"):
            parts.append(f"最新 {hit.get('latest_version')}")
        parts.append(f"兼容 {len(versions)} 个版本")
    if loaders:
        # 去重并保持稳定顺序。
        seen: set[str] = set()
        unique = []
        for label in loaders:
            if label not in seen:
                seen.add(label)
                unique.append(label)
        parts.append(" / ".join(unique[:4]))
    return " · ".join(parts) if parts else "兼容版本/加载器未标注"


def display_tags(hit: dict, limit: int = 6) -> list[str]:
    raw = hit.get("display_categories") or hit.get("categories") or []
    result: list[str] = []
    seen: set[str] = set()
    for item in raw:
        key = str(item).lower()
        if key in LOADER_LABELS or _MC_VERSION_RE.match(key):
            continue
        label = TAG_LABELS.get(key, key)
        if label not in seen:
            seen.add(label)
            result.append(label)
        if len(result) >= limit:
            break
    return result


def normalize_hit(hit: dict, source: str = "Modrinth") -> dict:
    """把 Modrinth 原始命中整理成 GUI 可直接使用的稳定字段。"""
    return {
        "id": str(hit.get("project_id") or hit.get("id") or ""),
        "slug": str(hit.get("slug") or ""),
        "title": str(hit.get("title") or hit.get("name") or "未命名资源"),
        "description": str(hit.get("description") or ""),
        "icon_url": str(hit.get("icon_url") or ""),
        "downloads": int(hit.get("downloads") or 0),
        "downloads_text": format_downloads(hit.get("downloads")),
        "date_modified": str(hit.get("date_modified") or ""),
        "date_created": str(hit.get("date_created") or ""),
        "updated_text": format_relative_time(hit.get("date_modified")),
        "updated_date": format_date(hit.get("date_modified")),
        "versions": list(hit.get("versions") or []),
        "latest_version": str(hit.get("latest_version") or ""),
        "categories": list(hit.get("categories") or []),
        "display_categories": list(hit.get("display_categories") or []),
        "tags": display_tags(hit),
        "project_type": str(hit.get("project_type") or ""),
        "author": str(hit.get("author") or ""),
        "source": source,
        # 地图等“链接型”来源使用 url/source_url；Modrinth 命中按 project_type+slug 补详情页。
        "url": str(
            hit.get("url")
            or (
                f"https://modrinth.com/{hit.get('project_type')}/{hit.get('slug')}"
                if hit.get("slug") and hit.get("project_type")
                else ""
            )
        ),
        "download_url": str(hit.get("download_url") or ""),
        "source_url": str(hit.get("source_url") or ""),
        "install_kind": str(hit.get("install_kind") or "file"),
        "raw": hit,
    }


def search_resources(
    category: str,
    query: str = "",
    game_version: str | None = None,
    loader: str | None = None,
    type_key: str | None = None,
    limit: int = 20,
    offset: int = 0,
    base: str = modrinth.DEFAULT_BASE,
    timeout: int = 25,
) -> tuple[list[dict], int]:
    """搜索在线资源，返回 (规范化命中列表, total_hits)。

    数据包使用已实测的特殊 facet；地图（source=worlds）路由到 world_sources 精选/适配器；
    皮肤等未接入在线源的分类抛出 ValueError，由 GUI 显示本地列表。
    """
    meta = category_meta(category)
    if not meta.get("online"):
        raise ValueError(f"{meta.get('label', category)} 暂无已接入的在线数据源")
    if meta.get("source") == "worlds":
        from . import world_sources

        return world_sources.search_worlds(
            query=query,
            game_version=game_version,
            genre=type_key if type_key and type_key != "all" else None,
            limit=limit,
            offset=offset,
        )
    project_type = meta.get("project_type")
    facets: list[list[str]] = []
    if category == "datapacks":
        facets.append(["project_type:mod"])
        facets.append(["categories:datapack"])
    else:
        facets.append([f"project_type:{project_type}"])
    if game_version:
        facets.append([f"versions:{game_version.strip()}"])
    category_filters: list[str] = []
    if loader and loader != "all":
        category_filters.append(loader)
    if type_key and type_key != "all" and type_key not in category_filters:
        category_filters.append(type_key)
    for key in category_filters:
        facets.append([f"categories:{key}"])

    params = {
        "query": query or "",
        "facets": __import__("json").dumps(facets, ensure_ascii=False),
        "limit": max(1, min(int(limit), 100)),
        "offset": max(0, int(offset)),
    }
    resp = requests.get(
        f"{base.rstrip('/')}/v2/search",
        params=params,
        headers=modrinth._headers(),
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    hits = [normalize_hit(item) for item in data.get("hits", []) or []]
    return hits, int(data.get("total_hits") or 0)


def icon_cache_path(url: str, cache_dir: str = ICON_CACHE_DIR) -> str:
    parsed = urlparse(url)
    suffix = os.path.splitext(parsed.path)[1].lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        suffix = ".png"
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    os.makedirs(cache_dir, exist_ok=True)
    return os.path.join(cache_dir, digest[:2], digest + suffix)


def download_icon(url: str, cache_dir: str = ICON_CACHE_DIR, timeout: int = 20) -> str:
    """下载远程图标到本地缓存；成功返回路径，失败抛异常。

    只缓存数据源返回的图标 URL，不内置第三方资源；下载后做基础图片校验。
    """
    if not url or not url.lower().startswith(("http://", "https://")):
        raise ValueError("图标 URL 无效")
    target = icon_cache_path(url, cache_dir)
    if os.path.isfile(target) and os.path.getsize(target) > 0:
        return target
    os.makedirs(os.path.dirname(target), exist_ok=True)
    resp = requests.get(url, headers=modrinth._headers(), timeout=timeout, stream=True)
    resp.raise_for_status()
    content_type = resp.headers.get("content-type", "").lower()
    if content_type and not content_type.startswith("image/"):
        raise ValueError(f"图标响应不是图片：{content_type}")
    tmp = target + ".part"
    with open(tmp, "wb") as f:
        for chunk in resp.iter_content(chunk_size=64 * 1024):
            if chunk:
                f.write(chunk)
    if os.path.getsize(tmp) <= 0:
        raise ValueError("图标内容为空")
    # Pillow 可用时做一次解码校验，避免把错误页/损坏文件缓存成图标。
    try:
        from PIL import Image

        with Image.open(tmp) as img:
            img.verify()
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise ValueError("图标图片解码失败")
    os.replace(tmp, target)
    return target
