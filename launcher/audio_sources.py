"""网络音源：像「网络音乐机 / Music HUD」那种模组的做法，把歌从接口拿到直链再播。

模组的套路（已核实）：不是去抓汽水/华为客户端正在播的流，而是
1. 起/接一个**网易云音乐 API 服务**（NeteaseCloudMusicApi / api-enhanced），
2. 用它的 ``/cloudsearch``、``/song/url`` 拿歌名和 **mp3 直链**，
3. 客户端把直链当普通音频流播。

这里只做同样的事，只用标准库（urllib），不打包任何第三方接口：

* ``NeteaseApi``：填一个 API 地址就能搜索、取直链。API 地址是你自己填的，
  可以是本机起的 ``http://127.0.0.1:3000``，也可以是别人部署的实例。
* ``is_stream_url`` / ``normalize_api_base``：校验输入，别把半截地址当接口用。
* 直链播放不需要这个类——QMediaPlayer 直接吃 http(s) 地址。

接口不可达、返回格式不对、这首歌没版权拿不到直链，都会抛 ``SourceError``，
由界面用人话显示，不假装在放。
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

#: 搜索接口优先用 cloudsearch（新版），失败再退回老的 search
SEARCH_PATHS = ("/cloudsearch", "/search")

#: r9.8：切到网络音源就直接出一份歌列表 —— 用这几个常用榜单（网易云歌单 ID）
CHARTS = (
    ("热歌榜", 3778678),
    ("新歌榜", 3779629),
    ("飙升榜", 19723756),
    ("原创榜", 2884035),
)
DEFAULT_CHART = CHARTS[0][1]
DEFAULT_TIMEOUT = 8.0


class SourceError(RuntimeError):
    """网络音源出错（连不上 / 格式不对 / 没直链），消息本身就是给人看的原因。"""


def is_stream_url(text: str) -> bool:
    low = (text or "").strip().lower()
    return low.startswith("http://") or low.startswith("https://")


def normalize_api_base(text: str) -> str:
    """把用户填的 API 地址整理成 ``http://host:port`` 形式（去尾斜杠、补协议）。"""
    raw = (text or "").strip()
    if not raw:
        raise SourceError("还没填音源 API 地址。")
    if not is_stream_url(raw):
        raw = "http://" + raw
    return raw.rstrip("/")


def _get_json(url: str, timeout: float = DEFAULT_TIMEOUT) -> dict:
    request = urllib.request.Request(url, headers={
        "User-Agent": "Qingyao/1.0 (+https://qingyao.local)",
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
    except Exception as exc:  # noqa: BLE001 - 统一转成人话
        raise SourceError(f"连不上音源接口：{type(exc).__name__}（地址对不对、服务有没有起来？）") from exc
    try:
        return json.loads(body.decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001
        raise SourceError("音源接口返回的不是 JSON，可能地址填的是网页而不是 API。") from exc


class NeteaseApi:
    """一个网易云音乐 API 客户端的极小子集：搜索 + 取直链。"""

    def __init__(self, base_url: str) -> None:
        self.base = normalize_api_base(base_url)

    # ---------------- 搜索 ----------------
    def search(self, keyword: str, limit: int = 20) -> list[dict]:
        keyword = (keyword or "").strip()
        if not keyword:
            raise SourceError("搜索词是空的。")
        query = urllib.parse.urlencode({"keywords": keyword, "limit": int(limit)})
        last_error: SourceError | None = None
        for path in SEARCH_PATHS:
            try:
                data = _get_json(f"{self.base}{path}?{query}")
            except SourceError as exc:
                last_error = exc
                continue
            songs = (data.get("result") or {}).get("songs") or []
            if songs:
                return [self._song_row(item) for item in songs]
            # 接口通了但没歌，不用再试下一个路径
            return []
        if last_error is not None:
            raise last_error
        return []

    @staticmethod
    def _song_row(item: dict) -> dict:
        artists = item.get("ar") or item.get("artists") or []
        names = [str(a.get("name") or "") for a in artists if isinstance(a, dict)]
        duration = item.get("dt") or item.get("duration") or 0
        try:
            seconds = int(int(duration) / 1000)
        except (TypeError, ValueError):
            seconds = 0
        return {
            "id": item.get("id"),
            "name": str(item.get("name") or "未命名"),
            "artist": " / ".join(n for n in names if n) or "未知歌手",
            "seconds": seconds,
        }

    # ---------------- 榜单（切进来就直接出歌列表） ----------------
    def chart_tracks(self, chart_id: int = DEFAULT_CHART, limit: int = 60) -> list[dict]:
        """拉一个榜单里的歌：``/playlist/track/all`` 拿不到再退回 ``/playlist/detail``。"""
        last_error: SourceError | None = None
        query = urllib.parse.urlencode({"id": int(chart_id), "limit": int(limit), "offset": 0})
        try:
            data = _get_json(f"{self.base}/playlist/track/all?{query}")
            songs = data.get("songs") or []
            if songs:
                return [self._song_row(item) for item in songs][: int(limit)]
        except SourceError as exc:
            last_error = exc
        try:
            data = _get_json(f"{self.base}/playlist/detail?id={int(chart_id)}&limit={int(limit)}")
            playlist = data.get("playlist") or {}
            songs = playlist.get("tracks") or []
            if songs:
                return [self._song_row(item) for item in songs][: int(limit)]
        except SourceError as exc:
            last_error = exc
        if last_error is not None:
            raise last_error
        return []

    # ---------------- 取直链 ----------------
    def song_url(self, track_id) -> str:
        if track_id in (None, ""):
            raise SourceError("没有歌曲 ID。")
        data = _get_json(f"{self.base}/song/url?id={urllib.parse.quote(str(track_id))}&br=320000")
        items = data.get("data") or []
        if not items:
            raise SourceError("接口没返回这首歌的播放地址（可能是 VIP / 无版权 / 该接口不支持这首歌）。")
        url = str((items[0] or {}).get("url") or "")
        if not url:
            raise SourceError("这首歌拿不到直链（版权方限制或需要登录），换一首试试。")
        return url


def describe(row: dict) -> str:
    """搜索结果的一行展示文本。"""
    secs = int(row.get("seconds") or 0)
    clock = f"{secs // 60}:{secs % 60:02d}" if secs else "--:--"
    return f"{row.get('name') or '未命名'} — {row.get('artist') or '未知歌手'}    {clock}"
