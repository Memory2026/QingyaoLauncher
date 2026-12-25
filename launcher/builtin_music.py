"""内置试听曲库（r9.10）。

包里自带 8 首原创合成曲（无版权问题，纯标准库 + ffmpeg 现场生成，见
tools/make_builtin_music.py），放 assets/builtin_music/，同时有一份 manifest.json
记着歌名、艺人、文件、时长。

用途：第一次打开音乐页、还没配音源 API 的时候，列表里也有歌能点 —— 不再是一片空白。
"""

from __future__ import annotations

import json
import os

MANIFEST = "manifest.json"
FOLDER = "builtin_music"


def folder() -> str:
    """assets/builtin_music 的绝对路径（兼容 PyInstaller 打包后的 _MEIPASS）。"""
    import sys

    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, "assets", FOLDER)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "assets", FOLDER)


def _load_manifest() -> list[dict]:
    path = os.path.join(folder(), MANIFEST)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:  # noqa: BLE001 - 缺了就当没有内置曲库
        return []
    tracks = data.get("tracks") if isinstance(data, dict) else None
    return tracks if isinstance(tracks, list) else []


def tracks() -> list[dict]:
    """返回还存在的内置曲目：[{name, artist, file, seconds, local}]。"""
    rows = []
    for item in _load_manifest():
        name = str(item.get("name") or "").strip()
        rel = str(item.get("file") or "").strip()
        if not name or not rel:
            continue
        path = os.path.join(folder(), rel)
        if not os.path.isfile(path):
            continue
        rows.append({
            "name": name,
            "artist": str(item.get("artist") or "内置曲库"),
            "seconds": int(item.get("seconds") or 0),
            "local": path,
            "builtin": True,
        })
    return rows


def count() -> int:
    return len(tracks())


def available() -> bool:
    return count() > 0


def describe() -> str:
    n = count()
    return f"包内自带 {n} 首原创试听曲" if n else "包内没有内置曲目"
