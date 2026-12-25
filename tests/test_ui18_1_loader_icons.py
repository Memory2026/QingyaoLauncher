import os
import sys
import tempfile
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from launcher import gui, loader_icons  # noqa: E402

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


# 1. 弹窗五项顺序与键名。
check(
    loader_icons.LOADER_ORDER == ("vanilla", "fabric", "forge", "neoforge", "quilt"),
    "加载器图标映射包含原版/Fabric/Forge/NeoForge/Quilt 五项且顺序固定",
)
for key in loader_icons.LOADER_ORDER:
    spec = loader_icons.icon_spec(key)
    check(bool(spec.get("label")), f"{key} 图标规格有显示名称")
    check(bool(spec.get("fallback", {}).get("bg")), f"{key} 失败占位有品牌底色")
    check(bool(spec.get("fallback", {}).get("fg")), f"{key} 失败占位有前景色")
    check(bool(spec.get("fallback", {}).get("initial")), f"{key} 失败占位有首字母")

# 2. 原版不再映射草方块；优先泥土/石头等原版语义贴图。
vanilla = loader_icons.icon_spec("vanilla")
check(vanilla["kind"] == "minecraft_dirt", "原版图标类型为 Minecraft 泥土/石头贴图")
check(bool(vanilla.get("mc_candidates")), "原版图标有本机资源候选列表")
check("dirt" in vanilla["mc_candidates"], "原版首选泥土贴图")
check("grass" not in vanilla["mc_candidates"], "原版候选列表不含草方块")
check(vanilla.get("remote_url") == "", "原版不使用远程加载器品牌图标")

# 3. 四个加载器均有独立官方/项目公开头像地址和缓存路径。
remote_keys = ["fabric", "forge", "neoforge", "quilt"]
urls = []
cache_paths = []
for key in remote_keys:
    spec = loader_icons.icon_spec(key)
    url = str(spec.get("remote_url") or "")
    check(url.startswith("https://avatars.githubusercontent.com/"), f"{key} 使用 GitHub 官方组织头像 HTTPS 地址")
    check(str(spec.get("source_url") or "").startswith("https://github.com/"), f"{key} 记录 GitHub 来源页")
    check(bool(spec.get("license")), f"{key} 记录图标许可/版权边界")
    urls.append(url)
    path = loader_icons.cached_icon_path(key, tempfile.mkdtemp(prefix="loader-icon-test-"))
    check(bool(path) and path.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")), f"{key} 有独立缓存文件路径")
    cache_paths.append(path)
check(len(set(urls)) == 4, "四个加载器远程图标 URL 互不相同")
check(len(set(cache_paths)) == 4, "四个加载器缓存路径互不相同，避免串图")

# 4. 旧别名和大小写归一化。
for alias in ("", "none", "grass", "dirt", "VANILLA", "Vanilla"):
    check(loader_icons.normalize_loader_id(alias) == "vanilla", f"别名 {alias!r} 归一到原版")
check(loader_icons.normalize_loader_id("FABRIC") == "fabric", "大写 FABRIC 归一到 fabric")
check(loader_icons.normalize_loader_id("unknown-loader") == "vanilla", "未知加载器安全回退原版规格")

# 5. 无本机资源/无缓存时返回 None，由 GUI 绘制占位，不抛异常。
with tempfile.TemporaryDirectory(prefix="loader-icon-official-empty-") as empty_cache:
    # 官方贴图缓存也隔离到空目录，避免机器上已有缓存影响“无图”分支。
    original_block_cached = loader_icons.cached_official_block
    loader_icons.cached_official_block = lambda key="vanilla", cache_directory=None: ""
    try:
        check(loader_icons.loader_icon_photo("vanilla", 34, "") is None, "原版无游戏目录且无官方缓存时不伪造图片")
    finally:
        loader_icons.cached_official_block = original_block_cached
with tempfile.TemporaryDirectory(prefix="loader-icon-empty-") as tmp:
    # 直接用临时目录计算路径，但 loader_icon_photo 默认使用正式缓存目录；
    # 这里通过 monkeypatch 验证无文件时的分支。
    original_cached = loader_icons.cached_icon_path
    loader_icons.cached_icon_path = lambda key, cache_directory=None: os.path.join(tmp, f"{key}.png")
    try:
        check(loader_icons.loader_icon_photo("fabric", 34) is None, "远程图标未缓存时返回 None 走占位")
    finally:
        loader_icons.cached_icon_path = original_cached

# 6. 原版不允许走远程下载；远程下载函数复用资源浏览器的图片校验。
try:
    loader_icons.ensure_loader_icon("vanilla")
    check(False, "原版不应调用远程加载器图标下载")
except ValueError:
    check(True, "原版远程下载被明确拒绝")

with tempfile.TemporaryDirectory(prefix="loader-icon-download-") as tmp:
    fake_path = os.path.join(tmp, "fabric.png")
    with open(fake_path, "wb") as f:
        f.write(b"fake-image-bytes")
    original_download = loader_icons.resource_browser.download_icon
    calls = []

    def fake_download(url, cache_dir=None, timeout=20):
        calls.append((url, cache_dir, timeout))
        return fake_path

    loader_icons.resource_browser.download_icon = fake_download
    try:
        result = loader_icons.ensure_loader_icon("fabric", timeout=9, cache_directory=tmp)
        check(result == fake_path, "ensure_loader_icon 返回下载缓存路径")
        check(len(calls) == 1 and calls[0][2] == 9, "下载超时参数正确传递")
    finally:
        loader_icons.resource_browser.download_icon = original_download

    def failing_download(url, cache_dir=None, timeout=20):
        raise RuntimeError("network blocked")

    loader_icons.resource_browser.download_icon = failing_download
    try:
        loader_icons.ensure_loader_icon("quilt", cache_directory=tmp)
        check(False, "远程图标下载失败应向上抛出，由 GUI 保留占位")
    except RuntimeError:
        check(True, "远程图标下载失败可被 GUI 捕获并回退占位")
    finally:
        loader_icons.resource_browser.download_icon = original_download

# 7. 已缓存远程图标可通过统一图片层加载。
with tempfile.TemporaryDirectory(prefix="loader-icon-photo-") as tmp:
    fake_path = os.path.join(tmp, "forge.png")
    with open(fake_path, "wb") as f:
        f.write(b"fake-image-bytes")
    original_cached = loader_icons.cached_icon_path
    original_load_photo = loader_icons.mc_icons.load_photo
    loader_icons.cached_icon_path = lambda key, cache_directory=None: fake_path if key == "forge" else ""
    loader_icons.mc_icons.load_photo = lambda path, size, cache_key: ("PHOTO", path, size, cache_key)
    try:
        photo = loader_icons.loader_icon_photo("forge", 40)
        check(photo == ("PHOTO", fake_path, 40, "loader_forge"), "已缓存 Forge 图标经统一图片层加载")
    finally:
        loader_icons.cached_icon_path = original_cached
        loader_icons.mc_icons.load_photo = original_load_photo

# 8. 无显示 mock Canvas：验证 GUI 方法的实际分支（图片成功/失败占位/异步调度/重绘）。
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

vanilla_canvas = FakeCanvas()
with patch.object(loader_icons, "loader_icon_photo", return_value=None), \
     patch.object(mock_app, "_schedule_vanilla_official_icon") as vanilla_schedule:
    mock_app._draw_loader_icon(vanilla_canvas, "vanilla", 34)
check(any(call[0] == "delete" for call in vanilla_canvas.calls), "原版图标绘制前清空 Canvas")
check(any(call[0] == "rectangle" and call[2].get("fill") == "#6D6D6D" for call in vanilla_canvas.calls),
      "原版无图片时绘制灰阶方块占位（UI19.11 起界面不许有棕/绿，只用灰阶）")
check(not any(call[0] == "image" for call in vanilla_canvas.calls), "原版无图片时不创建空图片项")
vanilla_schedule.assert_called_once_with(vanilla_canvas, "vanilla", 34)

fabric_canvas = FakeCanvas()
with patch.object(loader_icons, "loader_icon_photo", return_value=None), \
     patch.object(mock_app, "_schedule_loader_icon_download") as schedule_mock:
    mock_app._draw_loader_icon(fabric_canvas, "fabric", 34)
check(any(call[0] == "text" and call[2].get("text") == "F" for call in fabric_canvas.calls),
      "Fabric 未缓存时显示品牌色首字母占位")
schedule_mock.assert_called_once_with(fabric_canvas, "fabric", 34)

forge_canvas = FakeCanvas()
with patch.object(loader_icons, "loader_icon_photo", return_value="PHOTO"):
    mock_app._draw_loader_icon(forge_canvas, "forge", 40)
check(any(call[0] == "image" and call[2].get("image") == "PHOTO" for call in forge_canvas.calls),
      "Forge 缓存图片成功时绘制 PhotoImage")
check(forge_canvas._loader_photo == "PHOTO", "Canvas 保留 PhotoImage 引用防止被回收")

redraw_canvas = FakeCanvas()
redraw_canvas._loader_icon_loading = True
with patch.object(loader_icons, "loader_icon_photo", return_value="PHOTO"):
    mock_app._redraw_loader_icon(redraw_canvas, "neoforge", 34)
check(any(call[0] == "image" for call in redraw_canvas.calls), "异步下载完成后重绘 NeoForge 图标")
check(redraw_canvas._loader_icon_loading is False, "重绘结束后清除加载中标记")

# 9. GUI 源码静态断言：弹窗五项仍在，原版不再调用草方块绘制，占位使用独立品牌色。
gui_path = os.path.join(ROOT, "launcher", "gui.py")
with open(gui_path, "r", encoding="utf-8") as f:
    gui_source = f.read()
for loader_id, label in [
    ("vanilla", "原版（无加载器）"),
    ("fabric", "Fabric"),
    ("forge", "Forge"),
    ("neoforge", "NeoForge"),
    ("quilt", "Quilt"),
]:
    check(f'("{loader_id}", "{label}"' in gui_source, f"加载器选择弹窗保留 {loader_id} 选项与文案")

draw_start = gui_source.index("def _draw_loader_icon(")
fallback_start = gui_source.index("def _draw_loader_fallback(", draw_start)
draw_segment = gui_source[draw_start:fallback_start]
check("_draw_grass_icon" not in draw_segment, "加载器图标主方法不再直接绘制草方块")
check("loader_icons.loader_icon_photo" in draw_segment, "加载器图标主方法接入统一图标映射")
check("_schedule_loader_icon_download" in draw_segment, "远程图标缺失时后台下载并可重绘")

fallback_end = gui_source.index("def _schedule_loader_icon_download(", fallback_start)
fallback_segment = gui_source[fallback_start:fallback_end]
check("#6D6D6D" in fallback_segment, "原版失败占位使用灰阶方块像素（不再是泥土棕）")
check("#8b5a2b" not in fallback_segment and "#4f8a5b" not in fallback_segment,
      "原版占位不再出现泥土棕/竹绿")
check("loader_icons.fallback_style" in fallback_segment, "四个加载器失败占位使用各自品牌色")
check('fill="#5fa832"' not in fallback_segment and 'fill="#6aa84f"' not in fallback_segment,
      "加载器占位不使用草方块绿色")

# 9. NOTICE 必须记录五个图标来源与运行时缓存/不内置边界。
notice_path = os.path.join(ROOT, "NOTICE_素材来源_UI18.md")
with open(notice_path, "r", encoding="utf-8") as f:
    notice = f.read()
for token in ["FabricMC", "MinecraftForge", "neoforged", "QuiltMC", "loader_icons", "不内置"]:
    check(token in notice, f"NOTICE 记录加载器图标来源/边界：{token}")

print()
if FAILURES:
    print(f"UI18.1 加载器图标测试失败：{len(FAILURES)} 项")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("UI18_1_LOADER_ICONS_ALL_PASSED")
