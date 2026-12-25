"""Meting 风格歌单接口（r9.12）—— 不装服务也能直接拉歌单。

背景：之前要用户自己起一个 NeteaseCloudMusicApi，门槛太高。社区有一批
「Meting」实例（Meting / APlayer 那套），公开、无需 key，一次请求就返回

    [{"name": "歌名", "artist": "歌手", "url": "<直链或 302 到直链>", ...}, ...]

所以青瑶可以：填一个歌单链接/ID（或者直接用内置榜单）→ 拉回列表 → 点一首就放。
不需要用户装 Node、起服务。

实测（2026-12-25，本机）：
    https://api.injahow.cn/meting/?server=netease&type=playlist&id=3778678
    -> 200，返回歌名/歌手 + url；url 会 302 到 m701.music.126.net 的 320kbps mp3

风险如实说：这些是别人搭的公共实例，可能限流、改域名或哪天关掉。所以：
* 默认带多个实例，前一个失败自动换下一个；
* 全都不通时抛 SourceError，界面照旧用人话说明，不假装有歌；
* 用户填了自己的 API 地址时优先用他自己的（见 audio_sources.NeteaseApi）。
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

from .audio_sources import SourceError

#: 公共 Meting 实例（按顺序尝试）。参数风格一致：?server=&type=&id=
BASES = (
    "https://api.injahow.cn/meting/",
    "https://api.i-meto.com/meting/api",
)

SERVER = "netease"
TIMEOUT = 12.0
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def _get(url: str, timeout: float = TIMEOUT):
    request = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
    except Exception as exc:  # noqa: BLE001
        raise SourceError(f"连不上歌单接口：{type(exc).__name__}（公共实例可能挂了或限流）") from exc
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        raise SourceError("歌单接口返回的不是 JSON。") from exc


def parse_playlist_ref(text: str) -> str:
    """从歌单链接或纯 ID 里抠出歌单 ID；抠不出抛 SourceError。"""
    raw = (text or "").strip()
    if not raw:
        raise SourceError("先把歌单链接或歌单 ID 贴进来。")
    if raw.isdigit():
        return raw
    found = re.findall(r"(?:playlist|discover/toplist)[/?].*?id=(\d+)", raw) or re.findall(r"/(\d{5,})", raw)
    if found:
        return found[0]
    digits = re.findall(r"\d{5,}", raw)
    if digits:
        return digits[0]
    raise SourceError("这串里找不到歌单 ID（形如 https://music.163.com/playlist?id=3778678）。")


class MetingClient:
    """够用的三个能力：歌单、搜索、取直链（和 audio_sources.NeteaseApi 同签名）。"""

    def __init__(self, base: str = "") -> None:
        self.bases = (base.rstrip("/") + "/",) if base else BASES
        self.base = self.bases[0]

    # ---------------- 内部 ----------------
    def _request(self, **params) -> list:
        last: SourceError | None = None
        for base in self.bases:
            query = urllib.parse.urlencode({"server": SERVER, **params})
            try:
                data = _get(f"{base}?{query}")
            except SourceError as exc:
                last = exc
                continue
            if isinstance(data, list) and data:
                self.base = base
                return data
            if isinstance(data, list):        # 通了但空
                self.base = base
                return []
            last = SourceError("歌单接口返回的格式不对。")
        raise last or SourceError("所有公共歌单实例都没响应。")

    @staticmethod
    def _row(item: dict) -> dict:
        name = str(item.get("name") or item.get("title") or "未命名").strip()
        artist = str(item.get("artist") or item.get("author") or "未知歌手").strip()
        url = str(item.get("url") or "").strip()
        # Meting 的 url 常是它自己的 type=url 代理，形如 ...?type=url&id=123
        track_id = ""
        match = re.search(r"[?&]id=(\d+)", url)
        if match:
            track_id = match.group(1)
        return {"id": track_id or name, "name": name, "artist": artist,
                "seconds": 0, "url": url}

    # ---------------- 对外 ----------------
    def chart_tracks(self, chart_id, limit: int = 60) -> list[dict]:
        data = self._request(type="playlist", id=str(chart_id))
        return [self._row(item) for item in data][: int(limit)]

    def playlist(self, ref: str, limit: int = 200) -> list[dict]:
        playlist_id = parse_playlist_ref(ref)
        data = self._request(type="playlist", id=playlist_id)
        return [self._row(item) for item in data][: int(limit)]

    def search(self, keyword: str, limit: int = 20) -> list[dict]:
        keyword = (keyword or "").strip()
        if not keyword:
            raise SourceError("搜索词是空的。")
        data = self._request(type="search", id=keyword, limit=str(int(limit)))
        return [self._row(item) for item in data][: int(limit)]

    def song_url(self, track_id) -> str:
        """直接给 type=url 的代理地址（它自己会 302 到真 mp3）。"""
        if track_id in (None, ""):
            raise SourceError("没有歌曲 ID。")
        return f"{self.bases[0]}?server={SERVER}&type=url&id={urllib.parse.quote(str(track_id))}"
