"""从第三方音乐软件「拉」正在播放的信息（r9.12）。

能拉的：Windows 自带的 SMTC（System Media Transport Controls）会话信息 ——
网易云音乐、汽水音乐、QQ 音乐、Spotify 这类只要接了系统媒体控制，
就能读到「歌名 / 歌手 / 专辑 / 播放状态」，也能给它发「播放暂停 / 上一首 / 下一首」。

拉不到也不做的事（写清楚，别让人误会能"把它们整个曲库搬过来"）：
* 不抓它们的音频流（加密 + 不允许转发）；
* 不解密 .ncm / .qmc 缓存；
* 不模拟客户端登录、不逆向接口。

依赖：Windows 上需要 ``winsdk``（pywinrt 的打包，Python 3.9–3.12）。
没装就如实报「读不到」，界面会写清怎么装。非 Windows 一律不可用。
"""

from __future__ import annotations

import asyncio
import sys
import threading

#: 常见音乐软件的进程名 → 给人看的名字
APP_NAMES = {
    "cloudmusic.exe": "网易云音乐",
    "qqmusic.exe": "QQ 音乐",
    "kugou.exe": "酷狗音乐",
    "kuwo.exe": "酷我音乐",
    "soda.exe": "汽水音乐",
    "qishui.exe": "汽水音乐",
    "spotify.exe": "Spotify",
    "music.ui.exe": "华为音乐",
    "foobar2000.exe": "foobar2000",
    "potplayermini64.exe": "PotPlayer",
    "vlc.exe": "VLC",
}


class NowPlaying:
    """读第三方软件正在放什么 + 遥控它。读不到就 available=False 并给原因。"""

    def __init__(self) -> None:
        self.available, self.reason = self._probe()
        self._lock = threading.Lock()

    # ---------------- 能力探测 ----------------
    @staticmethod
    def _probe() -> tuple[bool, str]:
        if not sys.platform.startswith("win"):
            return False, "读第三方软件在放什么只在 Windows 上有效（当前系统不是 Windows）。"
        try:
            import winsdk.windows.media.control  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            return False, ("没装 winsdk，读不到第三方软件正在放什么。"
                           "装一下：python -m pip install winsdk"
                           f"（{type(exc).__name__}）")
        return True, "可以读到网易云 / 汽水这类软件正在放哪首（系统媒体控制）。"

    # ---------------- 读当前曲目 ----------------
    def current(self) -> dict:
        """返回 {title, artist, album, app, playing}；读不到返回 {}。"""
        if not self.available:
            return {}
        try:
            return self._run(self._read())
        except Exception:  # noqa: BLE001 - 第三方软件没开、会话切换中等都算"读不到"
            return {}

    async def _read(self) -> dict:
        from winsdk.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as _Manager,
        )

        manager = await _Manager.request_async()
        session = manager.get_current_session()
        if session is None:
            return {}
        props = await session.try_get_media_properties_async()
        info = session.get_playback_info()
        status = int(getattr(info, "playback_status", 0) or 0)
        app_id = ""
        try:
            app_id = str(session.source_app_user_model_id or "")
        except Exception:  # noqa: BLE001
            app_id = ""
        return {
            "title": str(getattr(props, "title", "") or "").strip(),
            "artist": str(getattr(props, "artist", "") or "").strip(),
            "album": str(getattr(props, "album_title", "") or "").strip(),
            "app": self._app_name(app_id),
            "playing": status == 4,      # 4 = PLAYING
            "status": status,
        }

    @staticmethod
    def _app_name(app_id: str) -> str:
        low = (app_id or "").lower()
        for key, name in APP_NAMES.items():
            if key in low:
                return name
        # AUMID 常形如 "CloudMusic.exe"；退一步用最后一段
        tail = low.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
        return APP_NAMES.get(tail, tail or "第三方播放器")

    # ---------------- 遥控 ----------------
    def control(self, action: str) -> bool:
        """action: play_pause / next / previous。成功返回 True。"""
        if not self.available:
            return False
        try:
            return bool(self._run(self._control(action)))
        except Exception:  # noqa: BLE001
            return False

    async def _control(self, action: str) -> bool:
        from winsdk.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as _Manager,
        )

        manager = await _Manager.request_async()
        session = manager.get_current_session()
        if session is None:
            return False
        if action == "play_pause":
            return bool(await session.try_toggle_play_pause_async())
        if action == "next":
            return bool(await session.try_skip_next_async())
        if action == "previous":
            return bool(await session.try_skip_previous_async())
        return False

    # ---------------- 内部：跑一次异步查询 ----------------
    @staticmethod
    def _run(coro):
        """每次查询单开一个事件循环 —— 低频轮询（2 秒一次）够用，也不和 Qt 抢线程。"""
        return asyncio.run(coro)


def describe(info: dict) -> str:
    """一行展示：♪ 歌名 — 歌手（网易云音乐）。"""
    title = str(info.get("title") or "").strip()
    artist = str(info.get("artist") or "").strip()
    app = str(info.get("app") or "").strip()
    if not title:
        return ""
    label = f"{title} — {artist}" if artist else title
    return f"{label}（{app}）" if app else label
