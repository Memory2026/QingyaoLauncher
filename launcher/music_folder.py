"""固定音乐文件夹（r9.12）—— 学模组的做法。

模组怎么放歌：它认死一个目录（比如 `config/xxx/music/`），你把音频丢进去，
下次打开它自己扫出来。这里照抄这个思路：

* 目录默认是 **程序目录下的 `music/`**（解压在哪就在哪，好找）；
* 那里不可写时（比如装在 Program Files 又没有管理员权限），退到用户目录
  `~/Qingyao/music`，并在界面上如实告诉你在哪；
* 第一次访问会建目录，并写一份 `放歌说明.txt`，免得用户不知道丢哪儿；
* 只认常见音频后缀（mp3/wav/flac/ogg/m4a/aac/opus），不递归到系统目录去瞎扫。
"""

from __future__ import annotations

import os
import subprocess
import sys

from .audio import AUDIO_SUFFIXES

#: 目录说明文件名
README = "放歌说明.txt"
README_TEXT = """把歌丢进这个文件夹就行。

支持格式：mp3 / wav / flac / ogg / m4a / aac / opus
（网易云的 .ncm、QQ 音乐的 .qmc / .mflac 是加密格式，青瑶读不了）

放好之后：
  青瑶 → 音乐 → 分类点「本地曲库」→ 会列出这里的所有歌，点一首就放。

子文件夹也会一起扫，你可以按歌手 / 专辑建目录。
玩家常问的那句「模组是怎么放歌的」—— 就是这个机制：认死一个目录。
"""


def _candidates() -> list[str]:
    """按优先级返回可能的音乐目录。"""
    roots: list[str] = []
    # 1) 程序所在目录（解压版就是它旁边）
    if getattr(sys, "frozen", False):
        roots.append(os.path.dirname(os.path.abspath(sys.executable)))
    else:
        roots.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    # 2) 用户目录兜底
    home = os.path.expanduser("~")
    roots.append(os.path.join(home, "Qingyao"))
    return [os.path.join(root, "music") for root in roots]


def _writable(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".write_test")
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
        return True
    except Exception:  # noqa: BLE001
        return False


def folder(create: bool = True) -> str:
    """当前使用的音乐文件夹（第一个可写的候选；都不可写就返回第一个）。"""
    candidates = _candidates()
    if not create:
        return candidates[0]
    for path in candidates:
        if _writable(path):
            return path
    return candidates[0]


def ensure() -> str:
    """确保目录和说明文件存在，返回目录路径。"""
    path = folder()
    try:
        os.makedirs(path, exist_ok=True)
        readme = os.path.join(path, README)
        if not os.path.isfile(readme):
            with open(readme, "w", encoding="utf-8") as fh:
                fh.write(README_TEXT)
    except Exception:  # noqa: BLE001
        pass
    return path


def scan(limit: int = 2000) -> list[str]:
    """扫这个文件夹（含子目录）里的音频，按文件名排序。"""
    path = ensure()
    found: list[str] = []
    try:
        for dirpath, _dirs, files in os.walk(path):
            for name in files:
                if os.path.splitext(name)[1].lower() in AUDIO_SUFFIXES:
                    found.append(os.path.join(dirpath, name))
                    if len(found) >= limit:
                        break
            if len(found) >= limit:
                break
    except Exception:  # noqa: BLE001
        return []
    return sorted(found, key=lambda p: os.path.basename(p).lower())


def open_in_explorer(path: str = "") -> bool:
    """在系统文件管理器里打开这个文件夹（Windows 资源管理器 / macOS 访达 / Linux）。"""
    target = path or ensure()
    try:
        if sys.platform.startswith("win"):
            os.startfile(target)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            # 用参数数组调用 open，避免路径里的空格/引号被 shell 解释
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:  # noqa: BLE001
        return False
