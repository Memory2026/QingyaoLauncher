"""r8.0 版本类型图标：四类官方方块贴图 + ``(kind, size)`` 内存缓存。

素材边界（不联网、不伪造品牌图）：

1. **仓库既有素材**：``assets/logo`` 下由官方 client.jar 贴图几何拼接的方块图标
   （草方块 / 命令方块 / 圆石 / 金块），对应 release / snapshot / old / april_fools；
2. **本机已安装资源**：``mc_icons.find_version_texture_ref`` 在用户游戏目录里探测到的
   纯文件贴图（``jar::条目`` 形式的引用不喂给 ``QPixmap``，它读不了 jar 内条目）；
3. 两者都取不到 → 画灰阶方块占位，并在 tooltip 写明「图标未缓存」。

缓存键为 ``(kind, size)``，常驻内存；滚动/重绘命中缓存时不再解码文件，
避免虚拟化表格每帧重新 ``QPixmap(path)``。
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

from .. import mc_icons

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGO_DIR = os.path.join(PROJECT_ROOT, "assets", "logo")

#: 版本分组键 → 仓库既有方块图标文件名（官方 client.jar 贴图几何拼接产物）。
_BUNDLED_FILES: dict[str, str] = {
    "release": "grass_block.png",
    "snapshot": "command_block.png",
    "old": "cobblestone.png",
    "april_fools": "gold_block.png",
}

#: 缓存：(kind, size) → (pixmap, tooltip)
_PIXMAP_CACHE: dict[tuple[str, int], tuple[QPixmap, str]] = {}

#: 占位 tooltip 文案（取不到素材时如实标注）。
UNAVAILABLE_TOOLTIP = "图标未缓存"


def _bundled_path(kind: str) -> str:
    name = _BUNDLED_FILES.get(kind or "")
    if not name:
        return ""
    path = os.path.join(LOGO_DIR, name)
    return path if os.path.isfile(path) else ""


def _local_texture_path(kind: str, game_dir: str) -> str:
    """在本机游戏资源里找一张纯文件贴图；jar 内条目引用不可用，跳过。"""
    candidates = mc_icons.VERSION_GROUP_CANDIDATES.get(kind or "", [])
    for rel in candidates:
        ref = mc_icons.find_version_texture_ref(game_dir or "", rel)
        if ref and "::" not in ref and os.path.isfile(ref):
            return ref
    return ""


def _placeholder_pixmap(size: int) -> QPixmap:
    """灰阶方块占位：明确不是官方素材，只用主题灰阶。"""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, False)
    side = max(4, size - 2)
    x = (size - side) // 2
    painter.fillRect(x, x, side, side, QColor("#9aa0a6"))
    painter.setPen(QColor("#6f7378"))
    painter.drawRect(x, x, side, side)
    painter.end()
    return pixmap


def version_icon_pixmap(kind: str, size: int = 18, game_dir: str = "") -> tuple[QPixmap, str]:
    """取版本类型图标。

    返回 ``(pixmap, tooltip)``：tooltip 为素材来源说明；取不到素材时
    tooltip 为 :data:`UNAVAILABLE_TOOLTIP`。

    缓存命中直接复用，不重新解码；同一 ``(kind, size)`` 只在第一次真正读文件。
    """
    kind = kind or "other"
    size = max(8, int(size))
    cache_key = (kind, size)
    cached = _PIXMAP_CACHE.get(cache_key)
    if cached is not None:
        return cached

    pixmap: QPixmap
    tooltip: str

    path = _bundled_path(kind)
    source = "bundled"
    if not path:
        path = _local_texture_path(kind, game_dir)
        source = "local"
    raw = QPixmap(path) if path else QPixmap()
    if raw.isNull():
        pixmap = _placeholder_pixmap(size)
        tooltip = UNAVAILABLE_TOOLTIP
    else:
        pixmap = raw.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        tooltip = "官方方块贴图（本机资源）" if source == "local" else "官方方块贴图"

    _PIXMAP_CACHE[cache_key] = (pixmap, tooltip)
    return pixmap, tooltip


def version_qicon(kind: str, size: int = 18, game_dir: str = "") -> QIcon:
    pixmap, _tooltip = version_icon_pixmap(kind, size, game_dir)
    return QIcon(pixmap)


def version_icon_tooltip(kind: str, game_dir: str = "") -> str:
    """只取 tooltip（缓存复用，不新增解码）。"""
    _pixmap, tooltip = version_icon_pixmap(kind, 18, game_dir)
    return tooltip


def icon_cache_stats() -> dict[str, int]:
    return {"pixmaps": len(_PIXMAP_CACHE)}


def icon_cache_clear() -> None:
    _PIXMAP_CACHE.clear()
