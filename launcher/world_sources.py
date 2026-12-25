# -*- coding: utf-8 -*-
"""在线世界 / 地图数据源适配器与内置精选索引。

设计原则（2026-12-23 r4）：
- 地图页复用与模组页相同的在线卡片 / 分页 / 筛选框架（见 gui._build_online_resource_browser）。
- 不伪造接口或地图数据：Modrinth 已实测没有独立 world 项目类型（facets
  ``project_type:world`` 的 total_hits=0），普通 ``query=map`` 多返回模组，不能冒充地图。
- 动态公开源（Planet Minecraft / CurseForge 等）在未完成授权、条款与稳定性验证前不启用；
  本模块只保留可插拔适配器位置 ``DYNAMIC_ADAPTERS``。
- 内置 ``CURATED_WORLDS`` 为离线兜底精选索引，每条必须是真实、公开、可核验的详情/来源 URL，
  不内置盗版或侵权文件，不提供未经核验的直链；无法自动下载时由 GUI 打开来源页。

字段尽量对齐 resource_browser.normalize_hit 的卡片结构，便于 GUI 直接渲染。
"""
from __future__ import annotations

from typing import Any, Callable

MODRINTH_SEARCH_URL = "https://api.modrinth.com/v2/search"
MODRINTH_PROJECT_TYPE_TAGS_URL = "https://api.modrinth.com/v2/tag/project_type"

# 地图类型下拉（key 稳定，label 中文展示）。
GENRES: list[tuple[str, str]] = [
    ("survival", "生存"),
    ("puzzle", "解谜"),
    ("adventure", "冒险"),
    ("horror", "恐怖"),
    ("parkour", "跑酷"),
    ("creative", "创意/建造"),
    ("other", "其他"),
]

# 内置精选地图索引：由联网调研逐条核验 URL 后填入；空列表时 GUI 显示诚实空状态。
# 每条字段：
#   id, title, author, description, mc_version, genre, source, source_url,
#   url(详情页), download_url(可选，仅在确有公开直链时填), icon_url(可选),
#   updated_text, downloads_text, tags(list[str])
CURATED_WORLDS: list[dict[str, Any]] = [
    # 1) Hielke 作者官网：详情页与封面均经 curl 实测 200（2026-12-23）。
    {
        "id": "hielke-parkour-paradise",
        "title": "Parkour Paradise",
        "author": "Hielke",
        "description": "Hielke 官方跑酷地图，约 100 个关卡，适合跑酷新手到进阶；作者官网提供 Java 版下载，Bedrock 版走 Minecraft Marketplace。",
        "mc_version": "26.3",
        "genre": "parkour",
        "source": "Hielke Maps 官网",
        "source_url": "https://hielkemaps.com/maps/parkour-paradise",
        "url": "https://hielkemaps.com/maps/parkour-paradise",
        "download_url": "",
        "icon_url": "https://hielkemaps.com/media/maps/parkour-paradise/thumbnail.jpg",
        "updated_text": "适用 Java 26.3（作者官网）",
        "downloads_text": "作者官网地图（下载量以官网为准）",
        "tags": ["跑酷", "100 关", "Hielke 官网"],
    },
    {
        "id": "hielke-parkour-spiral",
        "title": "Parkour Spiral",
        "author": "Hielke",
        "description": "Hielke 官方螺旋上升式跑酷地图，沿螺旋塔一路向上挑战，作者官网提供 Java 版下载。",
        "mc_version": "26.3",
        "genre": "parkour",
        "source": "Hielke Maps 官网",
        "source_url": "https://hielkemaps.com/maps/parkour-spiral",
        "url": "https://hielkemaps.com/maps/parkour-spiral",
        "download_url": "",
        "icon_url": "https://hielkemaps.com/media/maps/parkour-spiral/thumbnail.jpg",
        "updated_text": "适用 Java 26.3（作者官网）",
        "downloads_text": "作者官网地图（下载量以官网为准）",
        "tags": ["跑酷", "螺旋塔", "Hielke 官网"],
    },
    # 2) Planet Minecraft / MinecraftMaps 详情页经 web_fetch 成功核验（本云主机 curl 被 Cloudflare 403，不代表链接失效）。
    {
        "id": "pmc-diversity-3",
        "title": "Diversity 3",
        "author": "qmagnet",
        "description": "综合挑战冒险地图，融合解谜、跑酷、生存等多种玩法，支持 1–3 人合作；页面标注免费，作者保留所有权利。",
        "mc_version": "1.14.4",
        "genre": "adventure",
        "source": "Planet Minecraft",
        "source_url": "https://www.planetminecraft.com/project/diversity-3/",
        "url": "https://www.planetminecraft.com/project/diversity-3/",
        "download_url": "",
        "icon_url": "",
        "updated_text": "适用 MC 1.14.4",
        "downloads_text": "免费 · 1–3 人（2026-12-23 页面快照）",
        "tags": ["综合", "解谜", "跑酷", "生存", "多人"],
    },
    {
        "id": "mcm-poison",
        "title": "POISON",
        "author": "PatotatoMan",
        "description": "恐怖题材地图，页面提示需配合强制资源包并将渲染距离调到约 10 chunks；约 79.26 万下载、4.5 分（页面快照）。",
        "mc_version": "1.16.5",
        "genre": "horror",
        "source": "MinecraftMaps.com",
        "source_url": "https://www.minecraftmaps.com/45726-poison",
        "url": "https://www.minecraftmaps.com/45726-poison",
        "download_url": "",
        "icon_url": "",
        "updated_text": "适用 MC 1.16.5",
        "downloads_text": "约 79.26 万下载 · 4.5 分（2026-12-23 页面快照）",
        "tags": ["恐怖", "强制资源包", "解谜"],
    },
    {
        "id": "mcm-skyblock",
        "title": "SkyBlock",
        "author": "Noobcrew",
        "description": "经典浮岛生存地图，出生在浮空小岛上，靠有限资源完成挑战；是浮岛生存玩法的开山之作，约 300 万下载、4.3 分（页面快照）。",
        "mc_version": "1.16.4",
        "genre": "survival",
        "source": "MinecraftMaps.com",
        "source_url": "https://www.minecraftmaps.com/116-skyblock",
        "url": "https://www.minecraftmaps.com/116-skyblock",
        "download_url": "",
        "icon_url": "",
        "updated_text": "适用 MC 1.16.4（地图版本 2.1）",
        "downloads_text": "约 300 万下载 · 4.3 分（2026-12-23 页面快照）",
        "tags": ["生存", "空岛", "经典"],
    },
    {
        "id": "mcm-terra-restore-2",
        "title": "Terra Restore 2",
        "author": "Mithey",
        "description": "冒险 / CTM 地图，以修复被破坏的世界为主题；约 16.12 万下载、4.6 分（页面快照）。",
        "mc_version": "1.9",
        "genre": "adventure",
        "source": "MinecraftMaps.com",
        "source_url": "https://www.minecraftmaps.com/19646-terra-restore-2",
        "url": "https://www.minecraftmaps.com/19646-terra-restore-2",
        "download_url": "",
        "icon_url": "",
        "updated_text": "适用 MC 1.9",
        "downloads_text": "约 16.12 万下载 · 4.6 分（2026-12-23 页面快照）",
        "tags": ["冒险", "CTM", "剧情"],
    },
    {
        "id": "mcm-escape-the-house",
        "title": "Escape the House",
        "author": "GlxyLuke, Mickae",
        "description": "解谜 / 逃脱地图，在房屋中寻找线索逃出生天；约 9.06 万下载、4.5 分（页面快照）。",
        "mc_version": "1.18.1",
        "genre": "puzzle",
        "source": "MinecraftMaps.com",
        "source_url": "https://www.minecraftmaps.com/44543-escape-the-house",
        "url": "https://www.minecraftmaps.com/44543-escape-the-house",
        "download_url": "",
        "icon_url": "",
        "updated_text": "适用 MC 1.18.1",
        "downloads_text": "约 9.06 万下载 · 4.5 分（2026-12-23 页面快照）",
        "tags": ["解谜", "逃脱", "密室"],
    },
    {
        "id": "mcm-elytra-fall",
        "title": "Elytra Fall",
        "author": "pi314159265358978",
        "description": "飞行 / CTM 地图，以鞘翅滑翔与下落挑战为核心；约 20.32 万下载、4.5 分（页面快照）。",
        "mc_version": "1.9",
        "genre": "adventure",
        "source": "MinecraftMaps.com",
        "source_url": "https://www.minecraftmaps.com/19912-elytra-fall",
        "url": "https://www.minecraftmaps.com/19912-elytra-fall",
        "download_url": "",
        "icon_url": "",
        "updated_text": "适用 MC 1.9",
        "downloads_text": "约 20.32 万下载 · 4.5 分（2026-12-23 页面快照）",
        "tags": ["鞘翅飞行", "CTM", "挑战"],
    },
    {
        "id": "mcm-herobrines-mansion",
        "title": "Herobrine's Mansion: Remastered",
        "author": "Hypixel & Xiantis",
        "description": "经典冒险 / 恐怖地图 Herobrine's Mansion 的重制版，由 Hypixel 与 Xiantis 制作；页面注明地图版本 v1.1.1，约 5.9 万下载（页面快照）。",
        "mc_version": "1.11",
        "genre": "horror",
        "source": "MinecraftMaps.com",
        "source_url": "https://www.minecraftmaps.com/adventure-maps/herobrines-mansion-remastered",
        "url": "https://www.minecraftmaps.com/adventure-maps/herobrines-mansion-remastered",
        "download_url": "",
        "icon_url": "",
        "updated_text": "适用 MC 1.11（v1.1.1，页面注明不再支持 1.10）",
        "downloads_text": "约 5.9 万下载（2026-12-23 页面快照）",
        "tags": ["冒险", "恐怖", "经典重制"],
    },
    {
        "id": "mcm-asleep",
        "title": "Asleep",
        "author": "ninjanoah5（合作 razlight789）",
        "description": "冒险地图，被多位 YouTube 主播游玩过；页面建议渲染距离不低于约 12 chunks，约 21.1 万下载（页面快照）。",
        "mc_version": "1.8",
        "genre": "adventure",
        "source": "MinecraftMaps.com",
        "source_url": "https://www.minecraftmaps.com/adventure-maps/asleep",
        "url": "https://www.minecraftmaps.com/adventure-maps/asleep",
        "download_url": "",
        "icon_url": "",
        "updated_text": "适用 MC 1.8",
        "downloads_text": "约 21.1 万下载（2026-12-23 页面快照）",
        "tags": ["冒险", "主播游玩", "剧情"],
    },
    {
        "id": "pmc-greenfield",
        "title": "Greenfield - The Largest City In Minecraft",
        "author": "Greenfield 团队（所有者 THEJESTR）",
        "description": "大型现代城市建造项目，以真实比例还原城市；约 150 万下载、460 万浏览（页面快照）。当前下载文件的精确 MC 版本在抓取片段中未明确，标注为 unknown，下载前请在详情页核对。",
        "mc_version": "unknown",
        "genre": "creative",
        "source": "Planet Minecraft",
        "source_url": "https://www.planetminecraft.com/project/greenfield---new-life-size-city-project/",
        "url": "https://www.planetminecraft.com/project/greenfield---new-life-size-city-project/",
        "download_url": "",
        "icon_url": "",
        "updated_text": "版本未在详情页抓取片段明确（项目 v0.5.4）",
        "downloads_text": "约 150 万下载 · 460 万浏览（2026-12-23 页面快照）",
        "tags": ["创造", "城市建造", "大型项目"],
    },
    {
        "id": "mcm-winter-wonderland",
        "title": "Winter Wonderland",
        "author": "CardyCraft",
        "description": "节日主题生存地图，冰雪世界与冬季挑战；约 2.11 万下载、4.4 分（页面快照），页面正文称支持 Java 1.19+。",
        "mc_version": "1.20.1",
        "genre": "survival",
        "source": "MinecraftMaps.com",
        "source_url": "https://www.minecraftmaps.com/49968-winter-wonderland",
        "url": "https://www.minecraftmaps.com/49968-winter-wonderland",
        "download_url": "",
        "icon_url": "",
        "updated_text": "适用 MC 1.20.1（页面正文称 Java 1.19+）",
        "downloads_text": "约 2.11 万下载 · 4.4 分（2026-12-23 页面快照）",
        "tags": ["生存", "节日", "冰雪"],
    },
]

# 可插拔动态适配器：每个适配器签名 (query, game_version, genre, limit, offset)
# -> (hits: list[dict], total: int)，hits 使用与 CURATED_WORLDS 相同的字段。
# 当前没有已验证可用的公开动态源，保持空列表；接入前必须核对授权/条款/限流。
DYNAMIC_ADAPTERS: list[Callable[..., tuple[list[dict[str, Any]], int]]] = []


class WorldSourceError(RuntimeError):
    """世界地图数据源通用错误。"""


class WorldSourceUnavailable(WorldSourceError):
    """当前没有已验证可用的公开世界地图 API。"""


def genre_options() -> list[tuple[str, str]]:
    """供 GUI 类型下拉使用：第一项为“全部类型”。"""
    return [("all", "全部类型")] + list(GENRES)


def genre_label(key: str | None) -> str:
    for value, label in GENRES:
        if value == key:
            return label
    return "其他"


def available_sources() -> list[dict[str, Any]]:
    """返回当前适配器已知来源及真实状态；enabled=False 时 GUI 不提供假搜索。"""
    return [
        {
            "id": "curated",
            "name": "精选地图索引（内置离线）",
            "enabled": True,
            "status": f"内置 {len(CURATED_WORLDS)} 条真实公开地图索引",
            "detail": "仅收录公开详情页/来源链接，不内置盗版文件；部分地图需在浏览器手动下载。",
            "source_url": "",
        },
        {
            "id": "modrinth",
            "name": "Modrinth",
            "enabled": False,
            "status": "无独立 world 项目类型",
            "detail": (
                "已实测项目类型标签无 world；facets=[[\"project_type:world\"]] 的 total_hits=0。"
                "普通关键词 map 多返回模组，不能作为世界地图结果展示。"
            ),
            "source_url": MODRINTH_PROJECT_TYPE_TAGS_URL,
        },
        {
            "id": "planetminecraft",
            "name": "Planet Minecraft",
            "enabled": False,
            "status": "未接入稳定公开 API",
            "detail": "站点页面可人工浏览，但没有可依赖的公开 JSON 搜索/下载 API；接入前需核对条款与地图许可。",
            "source_url": "https://www.planetminecraft.com/",
        },
        {
            "id": "curseforge",
            "name": "CurseForge",
            "enabled": False,
            "status": "需要 API Key 且受条款限制",
            "detail": "CurseForge API 需密钥并遵守开发者条款；本启动器不内置密钥，暂不自动搜索/下载。",
            "source_url": "https://docs.curseforge.com/",
        },
    ]


def source_summary() -> str:
    """地图页筛选区下方的一行诚实来源说明。"""
    return (
        f"地图来源：内置精选公开索引 {len(CURATED_WORLDS)} 条（离线可查）；"
        "Modrinth 无独立世界类型，Planet Minecraft / CurseForge 暂未接入稳定公开 API。"
        "点击卡片在浏览器打开来源页，部分地图需手动下载（本轮未新增地图导入入口）。"
    )


def _matches_query(item: dict[str, Any], q: str) -> bool:
    if not q:
        return True
    haystack = " ".join(
        str(item.get(key, ""))
        for key in ("title", "author", "description", "genre", "mc_version", "source", "source_url", "url")
    )
    haystack += " " + " ".join(str(t) for t in (item.get("tags") or []))
    return q in haystack.lower()


def _clean_version(value: Any) -> str:
    """把抓取未明确的占位版本归一为空串，避免被当成真实版本参与筛选/展示。"""
    version = str(value or "").strip()
    if version.lower() in ("unknown", "n/a", "na", "?", "none", "未明确", "未知"):
        return ""
    return version


def _matches_version(item: dict[str, Any], game_version: str | None) -> bool:
    if not game_version:
        return True
    version = _clean_version(item.get("mc_version"))
    return not version or game_version.strip() in version


def _matches_genre(item: dict[str, Any], genre: str | None) -> bool:
    if not genre or genre == "all":
        return True
    return str(item.get("genre") or "other").lower() == genre.lower()


def _normalize_world_hit(item: dict[str, Any]) -> dict[str, Any]:
    """把精选/动态地图条目整理成 GUI 卡片字段（与 resource_browser.normalize_hit 对齐）。"""
    genre = str(item.get("genre") or "other")
    mc_version = _clean_version(item.get("mc_version"))
    source = str(item.get("source") or "精选地图")
    url = str(item.get("url") or item.get("source_url") or "")
    tags = list(item.get("tags") or [])
    if genre_label(genre) not in tags:
        tags.insert(0, genre_label(genre))
    if source and source not in tags:
        tags.append(source)
    return {
        "id": str(item.get("id") or f"world-{source}-{url}"),
        "slug": str(item.get("slug") or ""),
        "title": str(item.get("title") or "未命名地图"),
        "description": str(item.get("description") or "暂无简介"),
        "icon_url": str(item.get("icon_url") or ""),
        "downloads": int(item.get("downloads") or 0),
        "downloads_text": str(item.get("downloads_text") or "下载量未知"),
        "date_modified": str(item.get("updated_at") or ""),
        "date_created": "",
        "updated_text": str(item.get("updated_text") or "时间未知"),
        "updated_date": str(item.get("updated_date") or ""),
        "versions": [mc_version] if mc_version else [],
        "latest_version": mc_version,
        "categories": [genre],
        "display_categories": [genre_label(genre)],
        "tags": tags[:6],
        "project_type": "world",
        "author": str(item.get("author") or "未知作者"),
        "source": source,
        "url": url,
        "download_url": str(item.get("download_url") or ""),
        "source_url": str(item.get("source_url") or url),
        "install_kind": "link",
        "raw": dict(item),
    }


def search_worlds(
    query: str = "",
    filters: dict[str, Any] | None = None,
    source_id: str | None = None,
    game_version: str | None = None,
    genre: str | None = None,
    limit: int = 12,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """搜索在线/精选世界地图，返回 ``(规范化命中列表, total_hits)``。

    当前动态适配器为空，因此只检索内置精选索引；未来接入合规适配器时在此合并去重。
    分页由 ``offset/limit`` 控制，筛选（关键词/版本/类型）在切片前完成。
    """
    filters = filters or {}
    query = (query or filters.get("query") or "").strip().lower()
    game_version = game_version or filters.get("game_version")
    genre = genre or filters.get("genre")

    merged: list[dict[str, Any]] = []
    for item in CURATED_WORLDS:
        if not _matches_query(item, query):
            continue
        if not _matches_version(item, game_version):
            continue
        if not _matches_genre(item, genre):
            continue
        merged.append(_normalize_world_hit(item))

    for adapter in DYNAMIC_ADAPTERS:
        try:
            hits, _total = adapter(query, game_version, genre, limit, offset)
            merged.extend(_normalize_world_hit(h) for h in (hits or []))
        except Exception:  # noqa: BLE001 - 单个动态源失败不应拖垮精选列表
            continue

    # 去重（按 url / id），保持稳定顺序。
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for hit in merged:
        key = str(hit.get("url") or hit.get("id"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(hit)

    total = len(unique)
    limit = max(1, min(int(limit or 12), 100))
    offset = max(0, int(offset or 0))
    return unique[offset:offset + limit], total


def build_empty_state_text() -> str:
    """供 GUI 直接显示的中文空状态/来源说明。"""
    lines = [
        "在线世界：当前使用内置精选公开地图索引（离线可查），不自动搜索未验证的站点。",
        "Modrinth 没有独立 world 项目类型，实测 project_type:world 结果为 0；"
        "普通 map 搜索结果多为模组，不能冒充地图。",
        "Planet Minecraft / CurseForge 暂未接入稳定公开 API 或需要密钥与条款确认。",
        "点击地图卡片可在浏览器打开来源页；部分地图需手动下载后放入实例 saves 目录（本轮未新增导入按钮）。",
        "分享或下载他人地图前，请确认来源、版权与许可。",
    ]
    return "\n".join(lines)
