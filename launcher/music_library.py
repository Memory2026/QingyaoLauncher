"""本地音乐库：扫一个文件夹，做成能上一首 / 下一首 / 随机 / 单曲循环的播放列表。

播放本身仍然交给 ``launcher.audio.MusicEngine``（QMediaPlayer），这里只管「放哪些歌、
放第几首、放完接哪首」。没有歌曲标签解析依赖，显示名取文件名（去掉扩展名）。
"""

from __future__ import annotations

import os
import random

from .audio import AUDIO_SUFFIXES

#: 播放模式
ORDER = "order"          # 顺序播放，到头回第一首
SHUFFLE = "shuffle"      # 随机
REPEAT_ONE = "repeat_one"  # 单曲循环

MODES = (ORDER, SHUFFLE, REPEAT_ONE)
MODE_LABELS = {ORDER: "顺序播放", SHUFFLE: "随机播放", REPEAT_ONE: "单曲循环"}


def is_audio(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in AUDIO_SUFFIXES


def scan_folder(root: str, recursive: bool = True, limit: int = 2000) -> list[str]:
    """扫一个目录里的音频文件。目录不存在返回空列表，不做猜测。"""
    root = (root or "").strip()
    if not root or not os.path.isdir(root):
        return []
    found: list[str] = []
    if recursive:
        for dirpath, _dirs, files in os.walk(root):
            for name in files:
                if is_audio(name):
                    found.append(os.path.join(dirpath, name))
                    if len(found) >= limit:
                        break
            if len(found) >= limit:
                break
    else:
        for name in os.listdir(root):
            path = os.path.join(root, name)
            if os.path.isfile(path) and is_audio(name):
                found.append(path)
    return sorted(found, key=lambda p: os.path.basename(p).lower())


def title_of(path: str) -> str:
    """显示名：文件名去扩展名。"""
    return os.path.splitext(os.path.basename(path or ""))[0] or (path or "")


class Playlist:
    """一组歌 + 当前播放位置 + 播放模式。不持有播放器。"""

    def __init__(self, items: list[str] | None = None, mode: str = ORDER) -> None:
        self.items: list[str] = [p for p in (items or []) if p]
        self.index: int = 0
        self.mode: str = mode if mode in MODES else ORDER
        self._history: list[int] = []

    # ---------------- 基本状态 ----------------
    def __len__(self) -> int:
        return len(self.items)

    @property
    def current(self) -> str:
        if not self.items:
            return ""
        self.index = max(0, min(self.index, len(self.items) - 1))
        return self.items[self.index]

    def set_items(self, items: list[str], keep_current: bool = True) -> None:
        """换一批歌。``keep_current`` 为真时尽量停在同一首歌上。"""
        now = self.current if keep_current else ""
        self.items = [p for p in (items or []) if p]
        if now and now in self.items:
            self.index = self.items.index(now)
        else:
            self.index = 0
        self._history.clear()

    def select(self, index: int) -> str:
        if not self.items:
            return ""
        self.index = max(0, min(int(index), len(self.items) - 1))
        self._history.append(self.index)
        self._history = self._history[-50:]
        return self.current

    # ---------------- 前进 / 后退 ----------------
    def next(self) -> str:
        """下一首。单曲循环时返回当前这首本身。"""
        if not self.items:
            return ""
        if self.mode == REPEAT_ONE:
            return self.current
        if self.mode == SHUFFLE and len(self.items) > 1:
            choices = [i for i in range(len(self.items)) if i != self.index]
            self.index = random.choice(choices)
        else:
            self.index = (self.index + 1) % len(self.items)
        self._history.append(self.index)
        self._history = self._history[-50:]
        return self.current

    def previous(self) -> str:
        """上一首。优先回播放历史，没历史就往前退一格。"""
        if not self.items:
            return ""
        if self.mode == REPEAT_ONE:
            return self.current
        while self._history:
            last = self._history.pop()
            if last != self.index:
                self.index = last
                return self.current
        self.index = (self.index - 1) % len(self.items)
        return self.current

    def on_finished(self) -> str:
        """一首放完该放什么。顺序模式到头不回卷（返回空串表示停下）。"""
        if not self.items:
            return ""
        if self.mode == REPEAT_ONE:
            return self.current
        if self.mode == SHUFFLE:
            return self.next()
        if self.index + 1 < len(self.items):
            self.index += 1
            return self.current
        return ""

    def describe(self) -> str:
        if not self.items:
            return "播放列表空着"
        return f"{self.index + 1}/{len(self.items)} · {title_of(self.current)}"
