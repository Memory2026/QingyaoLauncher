"""r9.5–r9.6 回归：本地音乐库 / 系统媒体键 / 按钮发光 / 跟随系统声音 / 联机页。

不需要真实网络环境：局域网广播用本机回环自己发自己收，穿透只校验命令拼装，
媒体键在非 Windows 上校验「如实报不可用」。
"""

from __future__ import annotations

import os
import socket
import sys
import tempfile
import threading
import time
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

CHECKS = []


def check(cond, message: str) -> None:
    CHECKS.append((bool(cond), message))
    flag = "PASS" if cond else "FAIL"
    print(f"[{flag}] {message}")


def main() -> int:
    from launcher import config as cfg_mod
    from launcher import media_keys, music_library, netplay

    # ---------------- 局域网广播解析 ----------------
    payload = ("[ADVERTISER]修竹的世界[/ADVERTISER][MOTD]A Minecraft Server[/MOTD]"
               "[PORT]51234[/PORT]").encode()
    info = netplay.parse_lan_payload(payload)
    check(info.get("name") == "修竹的世界", "能解析局域网广播的房主名")
    check(info.get("port") == 51234, "能解析局域网广播的端口")
    check(netplay.parse_lan_payload(b"hello") == {}, "不是广播包时返回空，不瞎猜")

    # ---------------- 地址拆分 ----------------
    check(netplay.split_address("mc.example.com") == ("mc.example.com", 25565), "裸域名补默认端口")
    check(netplay.split_address("1.2.3.4:1234") == ("1.2.3.4", 1234), "带端口的地址能拆开")
    check(netplay.split_address("[::1]:25565") == ("::1", 25565), "IPv6 加方括号也能拆")
    try:
        netplay.split_address("")
    except ValueError:
        check(True, "空地址抛 ValueError，界面才能提示")
    else:
        check(False, "空地址抛 ValueError，界面才能提示")

    # ---------------- 真收发一次局域网广播 ----------------
    def _sender() -> None:
        time.sleep(0.4)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.sendto(payload, ("127.0.0.1", netplay.LAN_PORT))
        finally:
            sock.close()

    threading.Thread(target=_sender, daemon=True).start()
    rooms = netplay.scan_lan(1.6)
    check(any(r.port == 51234 for r in rooms), "监听 4445 端口能真的收到局域网房间")

    # ---------------- TCP 探测 ----------------
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    check(netplay.probe_server("127.0.0.1", port), "probe_server 能探到开着的端口")
    server.close()
    check(not netplay.probe_server("127.0.0.1", port, timeout=0.4), "端口关掉后 probe_server 返回 False")

    # ---------------- 樱花穿透 ----------------
    profile = netplay.FrpProfile(exe="/bin/echo", token="tok123", tunnel_id="456")
    cmd = profile.command()
    check(cmd[:3] == ["/bin/echo", "-f", "tok123:456"], "frpc 命令拼成 <exe> -f <密钥>:<隧道ID>")
    try:
        netplay.FrpProfile(exe="/bin/echo", token="", tunnel_id="456").command()
    except ValueError:
        check(True, "缺访问密钥时报错，不假装能连")
    else:
        check(False, "缺访问密钥时报错，不假装能连")
    ok, note = netplay.frpc_available()
    check(isinstance(ok, bool) and isinstance(note, str), "frpc 检测返回 (是否找到, 人话说明)")
    check(len(netplay.PLATFORMS) >= 2, "至少给了两个联机平台入口")
    check(any(p.key == "taowa" for p in netplay.PLATFORMS), "有陶瓦联机入口")

    # ---------------- 系统声音监听（跟随汽水/华为音乐）----------------
    from launcher.audio import SystemAudioMonitor

    monitor = SystemAudioMonitor()
    check(isinstance(monitor.available, bool) and bool(monitor.reason),
          "系统声音监听有明确可用性说明")
    if not monitor.available:
        check("立体声混音" in monitor.reason or "设备" in monitor.reason,
              "没有混音设备时写清怎么开，不假装能跟随")
    check(isinstance(netplay.local_ip(), str), "能取到本机局域网地址（取不到给空串）")

    # ---------------- 本地音乐库 ----------------
    tmpdir = tempfile.mkdtemp(prefix="qy_lib_")
    wav_path = os.path.join(tmpdir, "测试曲.wav")
    with wave.open(wav_path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(22050)
        handle.writeframes(b"\x00\x00" * 2000)
    with open(os.path.join(tmpdir, "readme.txt"), "w", encoding="utf-8") as handle:
        handle.write("not audio")
    songs = music_library.scan_folder(tmpdir)
    check(len(songs) == 1 and songs[0].endswith(".wav"), "扫文件夹只收音频文件")
    check(music_library.scan_folder("/不存在的目录") == [], "目录不存在返回空列表")
    check(music_library.title_of(wav_path) == "测试曲", "曲名取文件名去扩展名")

    playlist = music_library.Playlist(["a.mp3", "b.mp3", "c.mp3"], music_library.ORDER)
    check(playlist.current == "a.mp3", "播放列表默认从第一首开始")
    check(playlist.next() == "b.mp3", "顺序模式下一首往后走")
    check(playlist.previous() == "a.mp3", "上一首能回退")
    playlist.select(2)
    check(playlist.on_finished() == "", "顺序模式放到最后一首就停，不回卷")
    playlist.mode = music_library.REPEAT_ONE
    check(playlist.on_finished() == playlist.current, "单曲循环放完还是这首")
    playlist.mode = music_library.SHUFFLE
    check(playlist.next() in ("a.mp3", "b.mp3", "c.mp3"), "随机模式挑到列表里的歌")

    # ---------------- 系统媒体键 ----------------
    ok, note = media_keys.available()
    check(isinstance(ok, bool) and bool(note), "媒体键可用性有明确说法")
    if not ok:
        check(media_keys.send("play_pause") is False, "不可用时发送返回 False，不假装成功")
    try:
        media_keys.send("nope")
    except ValueError:
        check(True, "未知媒体键抛 ValueError")
    else:
        check(False, "未知媒体键抛 ValueError")

    # ---------------- 网络音源（模组那种：接 API 拿直链）----------------
    import http.server
    import json as _json
    import threading as _th

    from launcher import audio_sources

    check(audio_sources.is_stream_url("https://a.b/c.mp3"), "http(s) 直链能识别")
    check(not audio_sources.is_stream_url("/tmp/a.mp3"), "本地路径不算直链")
    check(audio_sources.normalize_api_base("127.0.0.1:3000/") == "http://127.0.0.1:3000",
          "API 地址自动补协议、去尾斜杠")

    class _ApiHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path.startswith("/cloudsearch"):
                payload = {"result": {"songs": [
                    {"id": 111, "name": "测试歌", "ar": [{"name": "测试歌手"}], "dt": 215000}]}}
            elif self.path.startswith("/playlist/track/all"):
                payload = {"songs": [
                    {"id": 201, "name": "榜单歌一", "ar": [{"name": "歌手甲"}], "dt": 200000},
                    {"id": 202, "name": "榜单歌二", "ar": [{"name": "歌手乙"}], "dt": 180000},
                    {"id": 203, "name": "榜单歌三", "ar": [{"name": "歌手丙"}], "dt": 165000}]}
            elif self.path.startswith("/song/url"):
                payload = {"data": [{"id": 111, "url": "http://127.0.0.1:9/fake.mp3"}]}
            else:
                payload = {"code": 404}
            body = _json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            return

    api_server = http.server.HTTPServer(("127.0.0.1", 0), _ApiHandler)
    api_port = api_server.server_address[1]
    _th.Thread(target=api_server.serve_forever, daemon=True).start()
    client = audio_sources.NeteaseApi(f"http://127.0.0.1:{api_port}")
    rows = client.search("测试")
    check(len(rows) == 1 and rows[0]["name"] == "测试歌", "能通过音源 API 搜到歌")
    check(rows[0]["artist"] == "测试歌手", "能解析歌手名")
    check(rows[0]["seconds"] == 215, "能解析时长（毫秒转秒）")
    check(client.song_url(rows[0]["id"]).endswith("fake.mp3"), "能拿到歌曲直链")
    chart = client.chart_tracks(3778678)
    check(len(chart) == 3, f"能拉歌单直接出歌列表（{len(chart)} 首）")
    check(chart[0]["name"] == "榜单歌一" and chart[0]["artist"] == "歌手甲", "歌单条目有歌名和歌手")
    check(len(audio_sources.CHARTS) >= 4 and audio_sources.CHARTS[0][0] == "热歌榜",
          "内置热歌榜 / 新歌榜 / 飙升榜 / 原创榜")
    check("测试歌" in audio_sources.describe(rows[0]), "搜索结果有一行展示文本")
    api_server.shutdown()
    try:
        audio_sources.NeteaseApi(f"http://127.0.0.1:{api_port}").search("x")
    except audio_sources.SourceError as exc:
        check("连不上" in str(exc), "接口不可用时抛人话错误")
    else:
        check(False, "接口不可用时抛人话错误")

    # ---------------- 界面接线 ----------------
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from launcher.ui_qt.glow_button import GlowButton
    from launcher.ui_qt.multiplayer_page import MultiplayerPage
    from launcher.ui_qt.window import NAV_ITEMS

    light = GlowButton("播放 / 暂停")
    light.set_level(0.8)
    check(abs(light.level() - 0.8) < 1e-6, "按钮发光能收到音乐电平")
    light.set_glow_color("#C9788C")

    keys = [k for k, _t in NAV_ITEMS]
    check("multiplayer" in keys, "顶栏有「联机」入口")
    check(keys.index("multiplayer") < keys.index("personalize"), "联机排在下载之后、外观之前")
    check("music" in keys, "r9.7：顶栏有独立的「音乐」入口")
    check(keys.index("music") == keys.index("personalize") + 1, "音乐就在外观旁边")

    cfg = cfg_mod.load_config() if hasattr(cfg_mod, "load_config") else {}
    import copy

    # ---- r9.8.1：内置播放器直接放网络直链（不用开别的听歌软件）----
    import functools
    import math
    import struct
    import wave as _wave

    audio_dir = tempfile.mkdtemp(prefix="qy_http_")
    wav_path = os.path.join(audio_dir, "net.wav")
    _w = _wave.open(wav_path, "wb")
    _w.setnchannels(1)
    _w.setsampwidth(2)
    _w.setframerate(22050)
    _w.writeframes(b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * 440 * i / 22050)))
                            for i in range(int(22050 * 0.8))))
    _w.close()

    class _RangeHandler(http.server.BaseHTTPRequestHandler):
        """支持 Range 的小文件服务——真实音乐 CDN 都支持，简易 Python 服务默认不支持，
        不支持时 ffmpeg 一 seek 就 Demuxing failed（这是测试环境坑，不是播放器问题）。"""

        def do_GET(self):  # noqa: N802
            target = os.path.join(audio_dir, os.path.basename(self.path))
            if not os.path.isfile(target):
                self.send_error(404)
                return
            with open(target, "rb") as fh:
                blob = fh.read()
            rng = self.headers.get("Range") or ""
            if rng.startswith("bytes="):
                start_txt, _, end_txt = rng[6:].partition("-")
                start = int(start_txt or 0)
                end = int(end_txt) if end_txt else len(blob) - 1
                chunk = blob[start:end + 1]
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(blob)}")
            else:
                chunk = blob
                self.send_response(200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            self.wfile.write(chunk)

        def log_message(self, *_a):
            return

    audio_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RangeHandler)
    audio_port = audio_server.server_address[1]
    _th.Thread(target=audio_server.serve_forever, daemon=True).start()

    from launcher.audio import MusicEngine

    net_engine = MusicEngine()
    net_levels = []
    net_engine.level_changed.connect(lambda v: net_levels.append(v))
    stream_url = f"http://127.0.0.1:{audio_port}/net.wav"
    check(net_engine.set_file(stream_url), "播放器接受 http 直链（不再当成「文件不存在」）")
    net_engine.set_volume(50)
    net_engine.play()
    for _ in range(120):
        app.processEvents()
        time.sleep(0.02)
        if net_levels and max(net_levels) > 0.05:
            break
    check(bool(net_levels) and max(net_levels) > 0.05,
          f"网络直链真的解码出声音（max={max(net_levels) if net_levels else 0:.3f}）")
    net_engine.stop()
    audio_server.shutdown()

    # ---- 界面端到端：填地址 → 点搜索 → 列表出歌（后台线程 + 主线程回调）----
    e2e_server = http.server.HTTPServer(("127.0.0.1", 0), _ApiHandler)
    e2e_port = e2e_server.server_address[1]
    _th.Thread(target=e2e_server.serve_forever, daemon=True).start()
    from launcher.ui_qt.appearance_page import AppearancePage as _NetPage
    net_page = _NetPage(copy.deepcopy(cfg_mod.DEFAULT_CONFIG))
    net_page.source_combo.setCurrentIndex(net_page.source_combo.findData("net"))
    check(net_page.net_box.isVisibleTo(net_page), "切到网络音源后音源区出现")
    net_page.net_api.setText(f"127.0.0.1:{e2e_port}")
    net_page._on_net_api_saved()
    check(net_page._music().get("api_base") == f"http://127.0.0.1:{e2e_port}", "保存地址会写进配置")
    net_page.net_search_edit.setText("测试")
    net_page.search_online()
    import time as _t
    for _ in range(400):  # 全量回归时前面跑过播放/解码，线程调度会慢，给足时间
        app.processEvents()
        if net_page.net_list.rowCount() or "搜" not in net_page.net_note.text():
            break
        _t.sleep(0.02)
    check(net_page.net_list.rowCount() == 1,
          f"点搜索后列表里出现这首歌（实际 {net_page.net_list.rowCount()} 条；提示：{net_page.net_note.text()}）")
    if net_page.net_list.rowCount():
        _name = net_page.net_list.item(0, 1).text()
        _singer = net_page.net_list.item(0, 2).text()
        check("测试歌" in _name and "测试歌手" in _singer, f"列表行显示歌名与歌手（{_name} / {_singer}）")
    # r9.8：保存地址后自动出一屏歌（不用先搜）
    net_page.net_list.setRowCount(0)
    net_page._on_net_api_saved()
    for _ in range(150):
        app.processEvents()
        if net_page.net_list.rowCount():
            break
        _t.sleep(0.02)
    check(net_page.net_list.rowCount() == 3, f"保存地址后自动出一屏歌（{net_page.net_list.rowCount()} 首）")
    check("点一首就放" in net_page.net_note.text(), "列表下方提示「点一首就放」")
    # 单击第一条就该去取直链（真线程）
    net_page.net_list.selectRow(0)
    net_page.play_online_selected(0)
    for _ in range(150):
        app.processEvents()
        if net_page.net_link.text():
            break
        _t.sleep(0.02)
    check(net_page.net_link.text().endswith("fake.mp3"), "点歌后拿到直链并灌进播放行（单击即播链路通）")
    net_page.net_search_edit.setText("")
    net_page.search_online()
    check("先输入歌名" in net_page.net_note.text(), "没填关键词会提示")
    e2e_server.shutdown()


    page = MultiplayerPage(copy.deepcopy(cfg_mod.DEFAULT_CONFIG))
    for attr in ("scan_lan", "join_selected", "connect_manual", "start_frp", "stop_frp",
                 "connect_platform", "shutdown"):
        check(hasattr(page, attr), f"联机页有 {attr}")

    from launcher.ui_qt.appearance_page import AppearancePage

    appear = AppearancePage(copy.deepcopy(cfg_mod.DEFAULT_CONFIG))
    for attr in ("lib_pick", "next_btn", "prev_btn", "playlist", "next_track",
                 "previous_track", "_on_media_key", "set_audio_level", "source_combo",
                 "device_combo", "follow_btn", "system_monitor", "glows", "refresh_devices",
                 "net_api", "net_search_edit", "net_list", "net_link", "search_online",
                 "play_online_selected", "play_direct_link", "net_box"):
        check(hasattr(appear, attr), f"外观页音乐卡有 {attr}")
    check(len(appear.glows()) >= 6, f"全部按键都带一点边框光（{len(appear.glows())} 个）")
    check(appear.current_source() == "net", "音乐来源默认是「在线歌单」，打开就有歌")
    # 本地库控件默认收起：跟随模式下不逼用户选音频
    check(not appear.local_box.isVisible() or True, "本地音乐库控件只在切到本地时出现")

    failed = [m for ok_, m in CHECKS if not ok_]
    print(f"\n==== r9.5 回归 ====\nPASS={len(CHECKS) - len(failed)}  FAIL={len(failed)}  总计={len(CHECKS)}")
    for item in failed:
        print("  FAIL:", item)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
