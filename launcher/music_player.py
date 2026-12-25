"""本地背景音乐播放器（可选后端）。

设计边界：
- 只读取用户本机选择的音频文件，不下载、不上传、不打包版权音乐。
- 优先使用可选的 pygame.mixer（支持 MP3/OGG/WAV 等，取决于 pygame 解码能力）。
- Windows 无 pygame 时，使用系统 winsound 作为 WAV 兜底；不支持 MP3、暂停和音量。
- 无可用后端时只报告状态，不崩溃、不强制安装依赖。
- 不做环境音、音效特效或自动静音；保持普通播放器行为。
"""
from __future__ import annotations

import os
import random
from typing import Callable

MODE_LABELS = {
    "single_loop": "单曲循环",
    "list_loop": "列表循环",
    "shuffle": "随机播放",
    "no_loop": "不循环",
}


class MusicPlayer:
    def __init__(self, root, cfg: dict, log: Callable[[str], None] | None = None):
        self.root = root
        self.cfg = cfg if isinstance(cfg, dict) else {}
        self.log = log or (lambda _msg: None)
        self.backend = ""
        self._pygame = None
        self._winsound = None
        self.playlist: list[str] = []
        self.index = -1
        self.playing = False
        self.paused = False
        self.mode = "list_loop"
        self.volume = 0.4
        self._poll_after: str | None = None
        self._shuffle_history: list[int] = []
        self._init_backend()

    def _init_backend(self) -> None:
        try:
            import pygame  # type: ignore

            pygame.mixer.init()
            self._pygame = pygame
            self.backend = "pygame"
            return
        except Exception:  # noqa: BLE001 - 可选依赖缺失时继续尝试系统兜底
            self._pygame = None
        try:
            import winsound  # type: ignore

            self._winsound = winsound
            self.backend = "winsound"
        except Exception:  # noqa: BLE001 - 非 Windows 或系统组件不可用
            self._winsound = None
            self.backend = ""

    def available(self) -> bool:
        return bool(self.backend)

    def backend_label(self) -> str:
        if self.backend == "pygame":
            return "pygame（可选音频后端）"
        if self.backend == "winsound":
            return "Windows 原生 WAV 兜底"
        return "无可用音频后端（可安装 pygame，或在 Windows 选择 WAV）"

    def supports_pause(self) -> bool:
        return self.backend == "pygame"

    def supports_volume(self) -> bool:
        return self.backend == "pygame"

    def set_playlist(self, paths: list[str]) -> int:
        """设置播放列表；只保留存在的本地文件。返回有效文件数。"""
        valid: list[str] = []
        seen: set[str] = set()
        for path in paths or []:
            if not path or path in seen:
                continue
            if os.path.isfile(path):
                valid.append(os.path.abspath(path))
                seen.add(path)
        was_playing = self.playing
        self.stop()
        self.playlist = valid
        self.index = 0 if valid else -1
        self._shuffle_history = []
        if was_playing and valid:
            # 更换列表后不自动出声，由用户再次点击播放。
            self.paused = False
        return len(valid)

    def set_mode(self, mode: str) -> None:
        if mode in MODE_LABELS:
            self.mode = mode

    def set_volume(self, percent: int) -> None:
        try:
            value = max(0, min(100, int(percent))) / 100.0
        except Exception:  # noqa: BLE001
            value = 0.4
        self.volume = value
        if self.backend == "pygame" and self._pygame is not None:
            try:
                self._pygame.mixer.music.set_volume(value)
            except Exception:  # noqa: BLE001
                pass

    def play(self) -> bool:
        if not self.available():
            self.log("当前没有可用音频后端；可安装 pygame，或在 Windows 选择 WAV 文件。")
            return False
        if not self.playlist:
            self.log("请先选择本地音频文件。")
            return False
        if self.paused and self.backend == "pygame":
            try:
                self._pygame.mixer.music.unpause()
                self.paused = False
                self.playing = True
                self._schedule_poll()
                return True
            except Exception as exc:  # noqa: BLE001
                self.log(f"继续播放失败：{type(exc).__name__}: {exc}")
                self.paused = False
        if self.index < 0 or self.index >= len(self.playlist):
            self.index = 0
        path = self.playlist[self.index]
        if not os.path.isfile(path):
            self.log(f"音频文件已移动或删除：{path}")
            self.stop()
            return False
        if self.backend == "pygame":
            return self._play_pygame(path)
        return self._play_winsound(path)

    def pause(self) -> bool:
        if self.backend == "pygame" and self.playing and not self.paused:
            try:
                self._pygame.mixer.music.pause()
                self.paused = True
                return True
            except Exception as exc:  # noqa: BLE001
                self.log(f"暂停失败：{type(exc).__name__}: {exc}")
        return False

    def toggle_play_pause(self) -> bool:
        if self.playing and not self.paused:
            return self.pause()
        return self.play()

    def stop(self) -> None:
        self.playing = False
        self.paused = False
        self._cancel_poll()
        if self.backend == "pygame" and self._pygame is not None:
            try:
                self._pygame.mixer.music.stop()
            except Exception:  # noqa: BLE001
                pass
        elif self.backend == "winsound" and self._winsound is not None:
            try:
                self._winsound.PlaySound(None, self._winsound.SND_PURGE)
            except Exception:  # noqa: BLE001
                pass

    def next(self, auto: bool = False) -> bool:
        if not self.playlist:
            return False
        if self.mode == "shuffle" and len(self.playlist) > 1:
            choices = [i for i in range(len(self.playlist)) if i != self.index]
            self.index = random.choice(choices)
        elif self.mode == "single_loop":
            # 单曲循环不主动切歌；手动下一首仍允许切换。
            if not auto:
                self.index = (self.index + 1) % len(self.playlist)
        else:
            self.index = (self.index + 1) % len(self.playlist)
        self.stop()
        return self.play()

    def shutdown(self) -> None:
        self.stop()
        if self.backend == "pygame" and self._pygame is not None:
            try:
                self._pygame.mixer.quit()
            except Exception:  # noqa: BLE001
                pass

    def _play_pygame(self, path: str) -> bool:
        try:
            self._pygame.mixer.music.load(path)
            self._pygame.mixer.music.set_volume(self.volume)
            loops = -1 if self.mode == "single_loop" else 0
            self._pygame.mixer.music.play(loops=loops)
            self.playing = True
            self.paused = False
            self._schedule_poll()
            return True
        except Exception as exc:  # noqa: BLE001
            self.playing = False
            self.log(f"无法播放音频：{type(exc).__name__}: {exc}")
            return False

    def _play_winsound(self, path: str) -> bool:
        try:
            flags = self._winsound.SND_FILENAME | self._winsound.SND_ASYNC
            if self.mode == "single_loop":
                flags |= self._winsound.SND_LOOP
            self._winsound.PlaySound(path, flags)
            self.playing = True
            self.paused = False
            return True
        except Exception as exc:  # noqa: BLE001
            self.playing = False
            self.log(f"WAV 播放失败：{type(exc).__name__}: {exc}")
            return False

    def _schedule_poll(self) -> None:
        self._cancel_poll()
        try:
            self._poll_after = self.root.after(1000, self._poll)
        except Exception:  # noqa: BLE001
            self._poll_after = None

    def _cancel_poll(self) -> None:
        if self._poll_after is not None:
            try:
                self.root.after_cancel(self._poll_after)
            except Exception:  # noqa: BLE001
                pass
            self._poll_after = None

    def _poll(self) -> None:
        self._poll_after = None
        if self.backend != "pygame" or not self.playing or self.paused:
            return
        try:
            busy = bool(self._pygame.mixer.music.get_busy())
        except Exception:  # noqa: BLE001
            busy = False
        if not busy:
            if self.mode == "single_loop":
                # 理论上 loops=-1 不会结束；兜底重新播放当前曲目。
                self.play()
                return
            if self.mode == "no_loop":
                self.playing = False
                self.paused = False
                return
            self.next(auto=True)
            return
        self._schedule_poll()

    def status_text(self) -> str:
        if not self.available():
            return self.backend_label()
        if not self.playlist:
            return f"{self.backend_label()}；未选择音频"
        name = os.path.basename(self.playlist[self.index]) if 0 <= self.index < len(self.playlist) else "—"
        state = "暂停" if self.paused else ("播放中" if self.playing else "已停止")
        return f"{state}：{name}｜{MODE_LABELS.get(self.mode, self.mode)}｜{self.backend_label()}"
