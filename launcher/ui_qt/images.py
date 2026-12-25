"""UI19 图标适配：只做“取路径 → QPixmap → 常驻缓存”，不新增任何素材来源。

- 原版（vanilla）：本机贴图 → 官方运行时缓存（loader_icons.vanilla_icon_source）；
- Fabric / Forge / NeoForge / Quilt：loader_icons 的运行时缓存 PNG（GitHub 组织头像）；
- 都取不到时返回 None，由界面画像素占位（泥土色块），不伪造品牌图标。
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

from .. import loader_icons

# (loader_id, size) → QPixmap：常驻引用，切页不重新解码。
_PIXMAP_CACHE: dict[tuple[str, int], QPixmap] = {}
_PATH_CACHE: dict[str, str] = {}


def placeholder_pixmap(size: int = 48, color: str = "#8b6b4a") -> QPixmap:
    """泥土色像素占位：取不到官方/品牌图时使用，明确不是“官方图标”。

    UI19.8 说明：用户明确“图标素材本身不动，草方块还是绿的”，所以这里保持原来的
    泥土色占位，不算界面配色方案的一部分；界面色板才是灰阶白底。
    """
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(color))
    painter = QPainter(pixmap)
    painter.setPen(QColor("#6f5336"))
    step = max(4, size // 4)
    for y in range(0, size, step):
        for x in range(0, size, step):
            if (x // step + y // step) % 2 == 0:
                painter.fillRect(x, y, step, step, QColor("#7d5f42"))
    painter.end()
    return pixmap


def fallback_loader_pixmap(loader_id: str, size: int = 28) -> QPixmap:
    """取不到官方/品牌图时的**可分辨**占位：原版画草方块，其余画彩色底 + 首字母。

    之前五个按钮都是同一张泥土格，新手看不出区别；这版每个加载器有自己的颜色和首字母，
    同时原版用草方块（绿顶 + 泥土底），一眼能认出「这是原版游戏」。
    """
    key = loader_icons.normalize_loader_id(loader_id)
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, False)
    cell = max(2, size // 8)

    if key == "vanilla":
        # 草方块：上 1/3 草绿、下 2/3 泥土，再撒几格深浅做出像素感
        top = max(1, size // 3)
        painter.fillRect(0, 0, size, top, QColor("#5fa44a"))
        painter.fillRect(0, top, size, size - top, QColor("#8b6b4a"))
        for y in range(0, size, cell):
            for x in range(0, size, cell):
                if (x // cell + y // cell) % 3 == 0:
                    color = QColor("#79bd63") if y < top else QColor("#7d5f42")
                    painter.fillRect(x, y, cell, cell, color)
        painter.end()
        return pixmap

    style = loader_icons.fallback_style(key)
    painter.fillRect(0, 0, size, size, QColor(style["bg"]))
    painter.setPen(Qt.NoPen)
    painter.fillRect(0, 0, size, max(2, size // 10), QColor(style["fg"]))
    font = painter.font()
    font.setBold(True)
    font.setPixelSize(max(9, int(size * 0.62)))
    painter.setFont(font)
    painter.setPen(QColor(style["fg"]))
    painter.drawText(pixmap.rect(), Qt.AlignCenter, style["initial"])
    painter.end()
    return pixmap


def icon_path(loader_id: str, game_dir: str = "") -> str:
    """返回可用图标文件路径；不存在返回空字符串（不抛异常、不联网）。"""
    loader_id = loader_icons.normalize_loader_id(loader_id)
    key = f"{loader_id}|{game_dir}"
    if key in _PATH_CACHE:
        return _PATH_CACHE[key]
    path = ""
    try:
        if loader_id == "vanilla":
            path = loader_icons.vanilla_icon_source(game_dir) or ""
        else:
            candidate = loader_icons.cached_icon_path(loader_id)
            path = candidate if candidate and os.path.isfile(candidate) else ""
    except Exception:  # noqa: BLE001 - 图标失败不影响界面
        path = ""
    _PATH_CACHE[key] = path
    return path


def loader_pixmap(loader_id: str, size: int = 48, game_dir: str = "") -> QPixmap:
    """取图标；缓存命中直接复用，未命中读文件一次，失败退回泥土占位。"""
    loader_id = loader_icons.normalize_loader_id(loader_id)
    cache_key = (loader_id, int(size))
    cached = _PIXMAP_CACHE.get(cache_key)
    if cached is not None and not cached.isNull():
        return cached
    path = icon_path(loader_id, game_dir)
    pixmap = QPixmap()
    if path:
        pixmap = QPixmap(path)
    if pixmap.isNull():
        pixmap = fallback_loader_pixmap(loader_id, size)
    else:
        pixmap = pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    _PIXMAP_CACHE[cache_key] = pixmap
    return pixmap


def loader_qicon(loader_id: str, size: int = 48, game_dir: str = "") -> QIcon:
    return QIcon(loader_pixmap(loader_id, size, game_dir))


def icon_cache_stats() -> dict[str, int]:
    return {"pixmaps": len(_PIXMAP_CACHE), "paths": len(_PATH_CACHE)}


def icon_cache_clear() -> None:
    _PIXMAP_CACHE.clear()
    _PATH_CACHE.clear()
