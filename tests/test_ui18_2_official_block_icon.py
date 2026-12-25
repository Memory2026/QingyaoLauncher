"""UI18.1.1：原版加载器图标“官方贴图运行时兜底”的无头测试。

覆盖：
- 缓存 key 按贴图名/来源分区（dirt/stone 互不串图）；
- HTTP Range 分段读取官方 jar 只拉目标条目，不整包下载；
- 官方贴图缺失/网络失败时回退泥土像素占位，且占位不是草方块；
- 原版图标来源判定（本机贴图 / 官方缓存 / 占位）；
- 自检文案说明“首次联网后自动下载”并打印原版图标实际来源；
- GUI 静态接入：原版也会调度后台下载，失败保留占位。
"""
import io
import json
import os
import struct
import sys
import tempfile
import zipfile
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from launcher import diagnostics, gui, loader_icons, mc_icons, official_assets  # noqa: E402

FAILURES = []

PNG_16 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x10\x00\x00\x00\x10\x08\x06\x00\x00\x00"
    b"\x1f\xf3\xffa\x00\x00\x00\x09pHYs\x00\x00\x0e\xc4\x00\x00\x0e\xc4\x01\x95+\x0e\x1b"
)


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


def build_jar(entries: dict[str, bytes], stored: bool = False) -> bytes:
    buf = io.BytesIO()
    mode = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
    with zipfile.ZipFile(buf, "w", mode) as zf:
        for name in sorted(entries):
            zf.writestr(name, entries[name])
    return buf.getvalue()


class FakeResponse:
    def __init__(self, status: int, content: bytes = b"", headers: dict | None = None):
        self.status_code = status
        self.content = content
        self.headers = headers or {}

    def json(self):
        return json.loads(self.content.decode("utf-8"))

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeTransport:
    """按 Range 头返回分片的假 HTTP 端点；统计实际传输字节数。"""

    def __init__(self, files: dict[str, bytes]):
        self.files = files
        self.bytes_sent = 0
        self.requests: list[tuple[str, str]] = []
        self.fail_urls: set[str] = set()

    def _file(self, url: str) -> bytes:
        if url in self.fail_urls:
            raise TimeoutError("simulated network failure")
        if url not in self.files:
            raise RuntimeError(f"unexpected url: {url}")
        return self.files[url]

    def head(self, url, headers=None, timeout=None, **kwargs):
        data = self._file(url)
        return FakeResponse(200, b"", {"content-length": str(len(data))})

    def get(self, url, headers=None, timeout=None, stream=False, **kwargs):
        data = self._file(url)
        rng = str((headers or {}).get("Range") or "")
        self.requests.append((url, rng))
        if not rng.startswith("bytes="):
            self.bytes_sent += len(data)
            return FakeResponse(200, data, {"content-length": str(len(data))})
        span = rng.split("=", 1)[1]
        start_s, end_s = span.split("-", 1)
        start = int(start_s)
        end = int(end_s) if end_s else len(data) - 1
        end = min(end, len(data) - 1)
        chunk = data[start:end + 1]
        self.bytes_sent += len(chunk)
        return FakeResponse(
            206, chunk,
            {"content-range": f"bytes {start}-{end}/{len(data)}", "content-length": str(len(chunk))},
        )


# ---------- 1. 规格与缓存分区 ----------
vanilla = loader_icons.icon_spec("vanilla")
check(vanilla["kind"] == "minecraft_dirt", "原版图标类型仍是 Minecraft 原版贴图")
check(vanilla.get("official_blocks") == ["dirt", "stone"], "原版官方贴图候选为泥土优先、石头兜底")
check("grass" not in (vanilla.get("official_blocks") or []), "官方贴图候选不含草方块")
check(vanilla.get("remote_url") == "", "原版仍然不使用品牌头像远程地址")
check(official_assets.BLOCK_ENTRY_TEMPLATE == "assets/minecraft/textures/block/{name}.png",
      "官方贴图取自 client.jar 的 assets/minecraft/textures/block 目录")

with tempfile.TemporaryDirectory(prefix="official-cache-") as cache_dir:
    dirt_path = official_assets.block_cache_path("dirt", cache_dir)
    stone_path = official_assets.block_cache_path("stone", cache_dir)
    other_source = official_assets.block_cache_path("dirt", cache_dir, source_key="https://example.invalid/manifest.json")
    check(dirt_path != stone_path, "泥土与石头缓存路径互不相同，避免串图")
    check(dirt_path != other_source, "不同来源的同一贴图缓存路径分区不同")
    check(os.path.dirname(dirt_path) == cache_dir, "贴图缓存写入 cache/official_icons 目录")
    check(dirt_path.endswith(".png") and "block_dirt" in os.path.basename(dirt_path),
          "缓存文件名带 block_<名称> 前缀便于排查")

# ---------- 2. Range 分段读取官方 jar ----------
target_entry = "assets/minecraft/textures/block/dirt.png"
jar_entries = {
    "META-INF/MANIFEST.MF": b"Manifest-Version: 1.0\n",
    "assets/minecraft/textures/block/dirt.png": PNG_16 + b"dirt-only-bytes",
    "assets/minecraft/textures/block/stone.png": PNG_16 + b"stone-only-bytes",
    "assets/minecraft/textures/block/grass_block_top.png": PNG_16 + b"grass",
}
# 再塞一批条目，让中央目录超过一次尾部读取的范围，验证分段扫描。
for idx in range(3000):
    jar_entries[f"com/mojang/example/Class{idx:04d}.class"] = bytes(
        ((idx * 37 + i * 11) % 256) for i in range(180)
    )
jar_bytes = build_jar(jar_entries, stored=True)
jar_url = "https://piston-data.mojang.com/v1/objects/test/client.jar"

transport = FakeTransport({jar_url: jar_bytes})
with patch.object(official_assets, "_requests", return_value=transport):
    entry = official_assets.find_remote_zip_entry(jar_url, target_entry, timeout=5)
    check(entry["name"] == target_entry, "Range 扫描中央目录可定位目标贴图条目")
    check(entry["method"] in (0, 8), "目标条目压缩方式被正确解析")
    transport.bytes_sent = 0
    transport.requests.clear()
    data = official_assets.read_remote_zip_entry(jar_url, target_entry, timeout=5)
    check(data == jar_entries[target_entry], "只读取目标条目并解压后内容与原文件一致")
    check(data.startswith(b"\x89PNG"), "解压出的官方贴图是 PNG")
    check(transport.bytes_sent < len(jar_bytes) * 0.8,
          f"分段读取未整包下载（单次读取传输 {transport.bytes_sent} / 全包 {len(jar_bytes)} 字节）")
    check(len(transport.requests) <= 8,
          f"单次读取的分段请求数受控（{len(transport.requests)} 次）")
    try:
        official_assets.find_remote_zip_entry(jar_url, "assets/minecraft/textures/block/zzz_missing.png", timeout=5)
        check(False, "缺失条目应抛 FileNotFoundError")
    except FileNotFoundError:
        check(True, "缺失条目抛 FileNotFoundError，由界面回退占位")

# 服务端忽略 Range（返回 200 整包）时仍能切出正确内容
class NoRangeTransport(FakeTransport):
    def get(self, url, headers=None, timeout=None, stream=False, **kwargs):
        data = self._file(url)
        self.bytes_sent += len(data)
        return FakeResponse(200, data, {"content-length": str(len(data))})


no_range = NoRangeTransport({jar_url: jar_bytes})
with patch.object(official_assets, "_requests", return_value=no_range):
    entry2 = official_assets.find_remote_zip_entry(jar_url, target_entry, timeout=5)
    data2 = official_assets.read_remote_zip_entry(jar_url, target_entry, timeout=5)
check(entry2["offset"] == entry["offset"], "不支持 Range 时仍解析出同一条目偏移")
check(data2 == jar_entries[target_entry], "不支持 Range 时切片兜底仍得到正确贴图")

# ---------- 3. fetch_block_texture 走官方清单 + 版本 JSON ----------
manifest_url = official_assets.OFFICIAL_MANIFEST
version_url = "https://piston-meta.mojang.com/v1/packages/test/26.4.1.json"
manifest_body = json.dumps({"latest": {"release": "26.4.1", "snapshot": "26w14a"},
                            "versions": [{"id": "26.4.1", "url": version_url}]}).encode()
version_body = json.dumps({"downloads": {"client": {"url": jar_url, "size": len(jar_bytes)}}}).encode()

with tempfile.TemporaryDirectory(prefix="official-fetch-") as cache_dir:
    transport2 = FakeTransport({manifest_url: manifest_body, version_url: version_body, jar_url: jar_bytes})
    with patch.object(official_assets, "_requests", return_value=transport2):
        path = official_assets.fetch_block_texture("dirt", cache_dir=cache_dir, timeout=5)
    check(os.path.isfile(path), "fetch_block_texture 写入本地缓存文件")
    with open(path, "rb") as f:
        cached = f.read()
    check(cached == jar_entries[target_entry], "缓存文件内容与官方 jar 内贴图一致")
    before = transport2.bytes_sent
    with patch.object(official_assets, "_requests", return_value=transport2):
        again = official_assets.fetch_block_texture("dirt", cache_dir=cache_dir, timeout=5)
    check(again == path and transport2.bytes_sent == before, "已缓存时不再发起任何网络请求")

    # 网络失败：fetch 抛异常，ensure 汇总后抛出，界面回退占位
    official_assets.reset_runtime_state()
    with tempfile.TemporaryDirectory(prefix="official-fail-") as fail_dir:
        broken = FakeTransport({manifest_url: manifest_body, version_url: version_body, jar_url: jar_bytes})
        broken.fail_urls.add(jar_url)
        with patch.object(official_assets, "_requests", return_value=broken):
            try:
                official_assets.ensure_block_texture_cached(("dirt", "stone"), fail_dir, timeout=5)
                check(False, "官方贴图下载失败应抛异常")
            except Exception:
                check(True, "官方贴图下载失败抛异常，由 GUI 保留占位")
            attempts = len(broken.requests)
            with patch.object(official_assets, "_requests", return_value=broken):
                try:
                    official_assets.ensure_block_texture_cached(("dirt", "stone"), fail_dir, timeout=5)
                except Exception:
                    pass
            check(len(broken.requests) == attempts, "同一进程内失败后不重复联网重试同一贴图")
        check(official_assets.cached_block_texture("dirt", fail_dir) == "",
              "下载失败不会留下空缓存文件")
    official_assets.reset_runtime_state()

# ---------- 4. 原版图标来源判定 ----------
with tempfile.TemporaryDirectory(prefix="official-source-") as tmp:
    cache_dir = os.path.join(tmp, "cache")
    game_dir = os.path.join(tmp, "game")
    check(loader_icons.vanilla_icon_source(game_dir, cache_dir) == "placeholder",
          "本机无贴图且无缓存时原版图标来源为占位")
    label = loader_icons.vanilla_icon_source_label(game_dir, cache_dir)
    check("首次联网后自动下载" in label, "占位状态在自检文案里说明会自动下载官方贴图")

    texture = os.path.join(game_dir, "assets", "minecraft", "textures", "block")
    os.makedirs(texture, exist_ok=True)
    with open(os.path.join(texture, "dirt.png"), "wb") as f:
        f.write(PNG_16)
    check(loader_icons.vanilla_icon_source(game_dir, cache_dir) == "local",
          "本机已有泥土贴图时优先使用本机资源")
    check("本机" in loader_icons.vanilla_icon_source_label(game_dir, cache_dir),
          "本机贴图来源在自检中明确标注")

    os.remove(os.path.join(texture, "dirt.png"))
    os.makedirs(cache_dir, exist_ok=True)
    cached_file = official_assets.block_cache_path("dirt", cache_dir)
    with open(cached_file, "wb") as f:
        f.write(PNG_16)
    check(loader_icons.vanilla_icon_source(game_dir, cache_dir) == "official_cache",
          "本机无贴图但官方缓存存在时来源为官方缓存")
    check("官方贴图运行时缓存" in loader_icons.vanilla_icon_source_label(game_dir, cache_dir),
          "官方缓存来源在自检中明确标注")

# ---------- 5. GUI：占位仍是泥土像素块，并会调度官方下载 ----------
class FakeCanvas:
    def __init__(self):
        self.calls = []
        self._loader_photo = None
        self._loader_icon_loading = False

    def delete(self, *args):
        self.calls.append(("delete", args))

    def create_rectangle(self, *args, **kwargs):
        self.calls.append(("rectangle", args, kwargs))
        return len(self.calls)

    def create_text(self, *args, **kwargs):
        self.calls.append(("text", args, kwargs))
        return len(self.calls)

    def create_image(self, *args, **kwargs):
        self.calls.append(("image", args, kwargs))
        return len(self.calls)

    def winfo_exists(self):
        return True


mock_app = gui.LauncherApp.__new__(gui.LauncherApp)
mock_app._current_game_dir = lambda: ""

canvas_placeholder = FakeCanvas()
with patch.object(loader_icons, "loader_icon_photo", return_value=None), \
     patch.object(mock_app, "_schedule_vanilla_official_icon") as vanilla_schedule:
    mock_app._draw_loader_icon(canvas_placeholder, "vanilla", 34)
check(any(call[0] == "rectangle" and call[2].get("fill") == "#6D6D6D" for call in canvas_placeholder.calls),
      "官方贴图不可用时绘制灰阶方块占位（UI19.11：界面只用灰阶）")
check(not any(call[0] == "text" for call in canvas_placeholder.calls),
      "原版占位不使用字母首字（原版语义块状占位）")
check(not any(call[0] == "image" for call in canvas_placeholder.calls), "原版无图时不创建空图片项")
vanilla_schedule.assert_called_once_with(canvas_placeholder, "vanilla", 34)

canvas_photo = FakeCanvas()
with patch.object(loader_icons, "loader_icon_photo", return_value="OFFICIAL_PHOTO"):
    mock_app._draw_loader_icon(canvas_photo, "vanilla", 34)
check(any(call[0] == "image" and call[2].get("image") == "OFFICIAL_PHOTO" for call in canvas_photo.calls),
      "官方贴图缓存可用时原版卡片绘制真实贴图")
check(canvas_photo._loader_photo == "OFFICIAL_PHOTO", "官方贴图 PhotoImage 引用被保留")

redraw_canvas = FakeCanvas()
redraw_canvas._loader_icon_loading = True
with patch.object(loader_icons, "loader_icon_photo", return_value="OFFICIAL_PHOTO") as photo_mock:
    mock_app._redraw_loader_icon(redraw_canvas, "vanilla", 34, "/tmp/game")
check(any(call[0] == "image" for call in redraw_canvas.calls), "后台下载完成后重绘原版图标")
check(photo_mock.call_args[0][2] == "/tmp/game", "重绘时把游戏目录传给统一图标层以优先用本机贴图")
check(redraw_canvas._loader_icon_loading is False, "重绘结束后清除加载中标记")

# ---------- 6. GUI 源码静态接入 ----------
gui_path = os.path.join(ROOT, "launcher", "gui.py")
with open(gui_path, "r", encoding="utf-8") as f:
    gui_source = f.read()
draw_start = gui_source.index("def _draw_loader_icon(")
fallback_start = gui_source.index("def _draw_loader_fallback(", draw_start)
draw_segment = gui_source[draw_start:fallback_start]
check("_schedule_vanilla_official_icon" in draw_segment, "原版图标缺失时调度官方贴图后台下载")
check("_schedule_loader_icon_download" in draw_segment, "四个加载器仍走品牌头像后台下载")
check("_draw_grass_icon" not in draw_segment, "加载器图标主方法仍不画草方块")
schedule_start = gui_source.index("def _schedule_vanilla_official_icon(")
schedule_segment = gui_source[schedule_start:gui_source.index("def _redraw_loader_icon(", schedule_start)]
check("ensure_vanilla_icon" in schedule_segment, "原版下载走 loader_icons 官方贴图入口")
check("self.root.after(0" in schedule_segment, "下载完成后回到主线程重绘")

# ---------- 7. 自检文案 ----------
check("首次打开启动器/首次联网后自动下载" in "".join([diagnostics._empty_cache_hint(0, "官方图标")]),
      "空缓存提示说明首次联网后自动下载")
check("已缓存" in diagnostics._empty_cache_hint(3, "官方图标"), "非空缓存提示为已缓存")
with open(os.path.join(ROOT, "launcher", "diagnostics.py"), "r", encoding="utf-8") as f:
    diag_source = f.read()
check("原版加载器图标来源" in diag_source, "自检打印原版图标实际使用来源")
check("vanilla_icon_source_label" in diag_source, "自检复用统一的来源判定函数")
check("cache/official_icons" in diag_source or "official_icon_cache_dir" in diag_source,
      "自检展示官方贴图缓存目录")

# ---------- 8. 文档与来源边界 ----------
notice_path = os.path.join(ROOT, "NOTICE_素材来源_UI18.md")
with open(notice_path, "r", encoding="utf-8") as f:
    notice = f.read()
for token in ["client.jar", "official_assets", "运行时缓存", "不内置"]:
    check(token in notice, f"NOTICE 记录官方贴图运行时缓存边界：{token}")

print()
if FAILURES:
    print(f"UI18.1.1 官方贴图兜底测试失败：{len(FAILURES)} 项")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("UI18_1_1_OFFICIAL_BLOCK_ICON_ALL_PASSED")
