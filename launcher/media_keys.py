"""系统媒体键：遥控汽水音乐 / 华为音乐这类已经在放歌的平台。

原理：Windows 给「播放/暂停、上一首、下一首、音量加减、静音」留了全局虚拟键
（VK 0xB3 / 0xB1 / 0xB0 / 0xAF / 0xAE / 0xAD）。我们只是把按键发出去，由系统转给
**当前正在播放的那个应用**，所以汽水、华为音乐、网易云都能控制，不需要它们的账号或 API。

限制（如实说明）：这条链路是「只发不收」——能控制，但读不到「现在在放哪首歌」。
要读歌名得走 Windows SMTC，那需要额外的运行时组件，本版不引。

macOS 走系统自带的 ``osascript``：播放/暂停、上一首、下一首发给「音乐」(Music.app)
或任何响应 AppleScript ``playpause``/``next track`` 的播放器，音量与静音走系统音量设置。
不支持 AppleScript 的第三方播放器可能没反应——这时如实提示，不假装控制成功。

其它平台直接报不可用，界面会写清楚原因，不会假装能用。
"""

from __future__ import annotations

import os
import subprocess
import sys

#: 虚拟键码
VK_NEXT_TRACK = 0xB0
VK_PREV_TRACK = 0xB1
VK_PLAY_PAUSE = 0xB3
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF

KEY_NAMES = {
    "play_pause": VK_PLAY_PAUSE,
    "next": VK_NEXT_TRACK,
    "previous": VK_PREV_TRACK,
    "volume_up": VK_VOLUME_UP,
    "volume_down": VK_VOLUME_DOWN,
    "mute": VK_VOLUME_MUTE,
}

KEY_LABELS = {
    "play_pause": "播放 / 暂停",
    "next": "下一首",
    "previous": "上一首",
    "volume_up": "音量 +",
    "volume_down": "音量 −",
    "mute": "静音",
}

KEYEVENTF_KEYUP = 0x0002


def _osascript(script: str, timeout: float = 6.0) -> tuple[bool, str]:
    """跑一段 AppleScript；返回 (是否成功, 输出或错误)。"""
    try:
        proc = subprocess.run(
            ["/usr/bin/osascript", "-e", script],
            capture_output=True, text=True, timeout=timeout, errors="replace",
        )
        if proc.returncode == 0:
            return True, (proc.stdout or "").strip()
        return False, ((proc.stderr or proc.stdout) or "").strip()
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"


#: macOS 上每个动作对应的 AppleScript（音乐播放控制 + 系统音量）
_MAC_SCRIPTS = {
    "play_pause": 'tell application "Music" to playpause',
    "next": 'tell application "Music" to next track',
    "previous": 'tell application "Music" to previous track',
    "volume_up": "set volume output volume ((output volume of (get volume settings)) + 6)",
    "volume_down": "set volume output volume ((output volume of (get volume settings)) - 6)",
    "mute": "set volume with output muted (not (output muted of (get volume settings)))",
}


def available() -> tuple[bool, str]:
    """返回 (能不能用, 说明)。"""
    if sys.platform == "darwin":
        if not os.path.isfile("/usr/bin/osascript"):
            return False, "找不到系统自带的 osascript，媒体键不可用。"
        return True, "可以遥控「音乐」(Music) 或响应 AppleScript 的播放器；音量/静音走系统音量。"
    if not sys.platform.startswith("win"):
        return False, "系统媒体键只支持 Windows 与 macOS（当前系统不支持）。"
    try:
        import ctypes  # noqa: F401

        ctypes.windll.user32  # noqa: B018 - 只是探一下有没有这个 API
    except Exception as exc:  # noqa: BLE001
        return False, f"读不到 Windows 输入接口：{type(exc).__name__}"
    return True, "可以遥控当前正在播放的音乐软件（汽水 / 华为音乐 / 网易云都吃这一套）。"


def send(action: str) -> bool:
    """发一个媒体键。``action`` 取 KEY_NAMES 的键名。"""
    if action not in KEY_NAMES:
        raise ValueError(f"不认识的媒体键：{action}")
    ok, _reason = available()
    if not ok:
        return False
    if sys.platform == "darwin":
        script = _MAC_SCRIPTS.get(action)
        if not script:
            return False
        done, _detail = _osascript(script)
        return done
    import ctypes

    vk = KEY_NAMES[action]
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, 0, 0)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    return True
