"""r9.4 英译中：把外部数据源（Modrinth 等）的英文简介翻成中文。

用户口径：「不翻译成英文，只把英文翻译成中文」——界面本身固定中文，
这里只负责把**外部拉回来的英文文本**本地化成中文。

翻译策略（逐级降级，绝不硬译）：

1. **整句精确表** ``SUMMARY_ZH``：高频模组 / 整合包 / 光影的简介人工译文，命中就用。
2. **短语替换** ``PHRASES``：按长到短替换常见短语（"shader pack" → "光影包" 等），
   替换后如果剩余英文单词占比仍 > ``KEEP_ENGLISH_RATIO``，说明这句没被覆盖，
   **原样返回英文**，界面上再用浅色标「英文原文」，不做生硬机翻。
3. 空串 / 纯中文直接返回。

所有译文都是人工写的，不来自任何在线翻译服务；没收录的句子保持英文原文。
"""
from __future__ import annotations

import re

#: 剩余英文单词占比超过这个阈值就判定「没覆盖」，原样保留英文。
KEEP_ENGLISH_RATIO = 0.35

#: 整句：外部英文简介 → 中文（人工译，命中即用）
SUMMARY_ZH: dict[str, str] = {
    # ---- 性能 / 优化 ----
    "A high-performance rendering engine replacement for Minecraft, which greatly improves frame rates":
        "高性能渲染引擎，替换原版渲染，帧率明显更高",
    "A high-performance rendering engine replacement for Minecraft, which greatly improves frame rates and reduces micro-stutter":
        "高性能渲染引擎，替换原版渲染，帧率明显更高、卡顿更少",
    "Lightweight and modular API providing common hooks and interoperability measures utilized by mods using the Fabric toolchain":
        "轻量模块化 API，给 Fabric 生态的模组提供通用钩子和互操作接口",
    "A modern shader pack loader for Minecraft intended to be compatible with existing OptiFine shader packs":
        "现代光影加载器，兼容现有的 OptiFine 光影包",
    "Using async path-tracing to hide Block/Entities that are not visible":
        "用异步路径追踪剔除视野外的方块与实体，提升帧率",
    "Configuration Library for Minecraft Mods":
        "给模组用的配置库（读写配置文件与图形化配置界面）",
    "Minecraft rich text formatting library":
        "Minecraft 富文本格式化库",
    "A library mod for Minecraft":
        "Minecraft 通用前置库",
    "Fabric mod that adds more biomes to the game":
        "给游戏增加更多生物群系的 Fabric 模组",
    "A mod that improves the performance of Minecraft":
        "提升 Minecraft 性能的模组",
    "THE most popular Minecraft mod for performance":
        "最常用的 Minecraft 性能优化模组",
    "Fast and useful minimap mod":
        "轻快好用的迷你地图模组",
    "A minimap mod that shows the world around you":
        "显示周身地形的迷你地图模组",
    "Highly customizable inventory HUD overlay":
        "高度可定制的背包 HUD 叠加显示",
    "JourneyMap - Real-time Mini-map and World Map":
        "JourneyMap：实时迷你地图与世界地图",
    "Just Enough Items (JEI)":
        "Just Enough Items（JEI）物品配方查询",
    "Inventory sorting mod":
        "背包一键整理的模组",
    "A mod that adds more structures to the world":
        "往世界里添加更多建筑结构的模组",
    "Quality of life improvements for Minecraft":
        "改善 Minecraft 日常操作体验的模组",
    "Adds a variety of decorative blocks":
        "添加多种装饰方块的模组",
    "Dynamic lighting mod":
        "动态光照模组（手持光源会照亮周围）",
    "Better sprinting, sneaking and flying controls":
        "更好用的疾跑、潜行与飞行操作",
    "A mod that adds backpacks":
        "添加背包道具的模组",
    "Adds new food and farming content":
        "添加新的食物与农业内容",
    "Adds new mobs to Minecraft":
        "给 Minecraft 添加新的生物",
    "A magic mod for Minecraft":
        "Minecraft 魔法类模组",
    "Technology and machinery mod":
        "科技与机械类模组",
    "Storage and sorting solutions":
        "仓储与整理的解决方案",
    "A questing mod for modpacks":
        "给整合包用的任务系统模组",
    "Sodium-compatible shader support":
        "在 Sodium 环境下支持光影",
    "Adds realistic world generation":
        "更真实的世界生成",
    "Better world generation for Minecraft":
        "改进 Minecraft 的世界生成",
    "Performance mod for the client":
        "客户端性能优化模组",
    "Improves the performance of Minecraft":
        "提升 Minecraft 的运行性能",
    # ---- 光影 ----
    "A shaderpack that aims to be realistic":
        "追求写实风格的光影包",
    "High quality shaders for Minecraft":
        "高质量 Minecraft 光影",
    "A lightweight shaderpack":
        "轻量级光影包",
    "Performance-friendly shaders":
        "对性能友好的光影包",
    "A shader pack focused on performance":
        "主打性能的光影包",
    # ---- 整合包 ----
    "A lightweight modpack":
        "轻量整合包",
    "A kitchen-sink modpack":
        "大杂烩整合包（什么都有）",
    "A questing-focused modpack":
        "以任务线为主的整合包",
    "Vanilla-like modpack with quality of life mods":
        "接近原版、只加体验优化模组的整合包",
    # ---- 资源包 / 地图 ----
    "A resource pack that improves vanilla textures":
        "改进原版材质的美化资源包",
    "A 32x resource pack":
        "32x 分辨率资源包",
    "A survival map for Minecraft":
        "Minecraft 生存地图",
    "An adventure map for Minecraft":
        "Minecraft 冒险地图",
}

#: 短语级替换（按长度从长到短匹配；只在覆盖足够时使用）
PHRASES: tuple[tuple[str, str], ...] = tuple(sorted({
    # 通用结构
    "a high-performance": "高性能",
    "high performance": "高性能",
    "performance-friendly": "对性能友好",
    "frame rates": "帧率",
    "micro-stutter": "卡顿",
    "rendering engine": "渲染引擎",
    "replacement for": "替换",
    "compatible with": "兼容",
    "intended to be": "目标是",
    "which greatly improves": "大幅提升",
    "and reduces": "并减少",
    # 领域词
    "shader pack loader": "光影加载器",
    "shaderpack loader": "光影加载器",
    "shader pack": "光影包",
    "shaderpack": "光影包",
    "shaders": "光影",
    "resource pack": "资源包",
    "resourcepack": "资源包",
    "mod loader": "模组加载器",
    "modpack": "整合包",
    "modpacks": "整合包",
    "datapack": "数据包",
    "data pack": "数据包",
    "library mod": "前置库",
    "library": "前置库",
    "configuration": "配置",
    "config": "配置",
    "api": "API",
    "hooks": "钩子",
    "interoperability": "互操作",
    "toolchain": "工具链",
    "lightweight": "轻量",
    "modular": "模块化",
    "providing": "提供",
    "utilized by": "供……使用",
    "mods using": "使用",
    "blocks": "方块",
    "entities": "实体",
    "visible": "可见",
    "not visible": "不可见",
    "path-tracing": "路径追踪",
    "async": "异步",
    "hide": "隐藏",
    "minimap": "迷你地图",
    "world map": "世界地图",
    "real-time": "实时",
    "inventory": "背包",
    "sorting": "整理",
    "quests": "任务",
    "questing": "任务",
    "mobs": "生物",
    "biomes": "生物群系",
    "structures": "建筑结构",
    "world generation": "世界生成",
    "worldgen": "世界生成",
    "decoration": "装饰",
    "decorative": "装饰",
    "blocks": "方块",
    "lighting": "光照",
    "backpacks": "背包",
    "food": "食物",
    "farming": "农业",
    "technology": "科技",
    "machinery": "机械",
    "storage": "仓储",
    "magic": "魔法",
    "adventure": "冒险",
    "survival": "生存",
    "realistic": "写实",
    "vanilla": "原版",
    "quality of life": "体验优化",
    "optimization": "优化",
    "performance": "性能",
    "textures": "材质",
    "player": "玩家",
    "client": "客户端",
    "server": "服务端",
    "new": "新的",
    "adds": "添加",
    "adding": "添加",
    "improves": "改进",
    "improve": "改进",
    "better": "更好的",
    "more": "更多",
    "and": "并",
    "for": "用于",
    "with": "带",
    "that": "",
    "your": "你的",
    "you": "你",
}.items(), key=lambda pair: (-len(pair[0]), pair[0])))

_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]{1,}")
_CJK_RE = re.compile(r"[\u3400-\u9fff]")


def _en_word_count(text: str) -> int:
    return len(_WORD_RE.findall(text or ""))


def _apply_phrases(text: str) -> str:
    """按长到短替换短语；保留英文品牌名（Fabric/Forge/NeoForge/Quilt/Sodium 等）。"""
    out = text
    for en, zh in PHRASES:
        if not en:
            continue
        pattern = re.compile(rf"(?<![A-Za-z]){re.escape(en)}(?![A-Za-z])", re.IGNORECASE)
        out = pattern.sub(zh, out)
    # 清理替换后多余的空格/标点
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\s+([，。、；：])", r"\1", out)
    out = out.replace(", ", "，").replace(".", "。").strip(" 。") + "。"
    return out


def localize_description(text: str) -> tuple[str, bool]:
    """返回 ``(展示文本, 是否已译成中文)``。

    没把握的句子原样返回英文 + ``False``，界面会标「英文原文」，不假装译过。
    """
    raw = str(text or "").strip()
    if not raw:
        return "", True
    if raw in SUMMARY_ZH:
        return SUMMARY_ZH[raw], True
    # 首句截断匹配：很多简介是「主句 + 换行补充说明」
    head = raw.split("\n")[0].strip().rstrip(".")
    if head in SUMMARY_ZH:
        return SUMMARY_ZH[head], True
    # 已经带中文（CJK 字符）就原样返回，绝不二次加工
    if _CJK_RE.search(raw):
        return raw, True
    if not _en_word_count(raw):
        return raw, True  # 没有英文，原样
    candidate = _apply_phrases(head or raw)
    remaining = _en_word_count(candidate)
    original = max(1, _en_word_count(head or raw))
    if remaining / original <= KEEP_ENGLISH_RATIO:
        return candidate, True
    return raw, False


def localize_tags(tags) -> list[str]:
    """标签兜底：没收录的英文标签原样保留（不猜）。"""
    from .resource_browser import TAG_LABELS

    out: list[str] = []
    for tag in tags or []:
        key = str(tag)
        out.append(TAG_LABELS.get(key.lower(), key))
    return out


def coverage() -> dict:
    return {"sentences": len(SUMMARY_ZH), "phrases": len(PHRASES),
            "keep_english_ratio": KEEP_ENGLISH_RATIO}
